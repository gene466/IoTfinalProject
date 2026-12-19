"""Backtrack one driven branch using the outbound trace and front camera."""

from bisect import bisect_right
from collections import deque
from dataclasses import replace
from math import atan, degrees
from pathlib import Path
import json
from time import monotonic, monotonic_ns

import cv2
import numpy as np

from navigation.actuators.drive import STEERING_LIMIT_DEGREES
from navigation.camera.line_detector import LineDetector, DetectorConfig, _dark_runs
from navigation.edge import EdgeTracker
from navigation.navigator import FollowResult, MAX_FRAME_AGE_SECONDS, RouteStep, _write_debug_frames


# The forward-facing camera may see only floor just beyond the tape end.
STARTUP_REPLAY_SECONDS = 0.5
ENDPOINT_ACQUIRE_SECONDS = 1.25


def load_route(path: Path, branch: str):
    """Read a previous forward panel recording, including older panel versions."""
    if path.is_dir():
        path = path / "frames.jsonl"
    steps = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row.get("reverse"):
                break
            if row.get("branch", branch) != branch:
                raise ValueError("Route and requested branch disagree")
            if row.get("steering_degrees") is None:
                continue
            d = row["detection"]
            steps.append(RouteStep(row["received_ns"], row["steering_degrees"],
                                   row["commanded_throttle"], d["reason"] == "y_junction",
                                   row.get("route_offset", d["offset"]),
                                   row.get("route_heading", d["path_heading_degrees"])))
    return steps


class ReturnPath:
    """Estimate travel by integrating throttle over time, anchored at the fork."""

    def __init__(self, steps, throttle, time_scale=1.0):
        if not 0.09 <= throttle <= 0.15 or not 0.5 <= time_scale <= 2:
            raise ValueError("Invalid reverse throttle or time scale")
        if not 3 <= len(steps) <= 600:
            raise ValueError("Need a forward recording with a Y and an exit")
        for step in steps:
            if (not 0.09 <= step.throttle <= 0.15 or not abs(step.steering) <= STEERING_LIMIT_DEGREES
                    or not abs(step.offset) <= 1 or not abs(step.heading) <= 90):
                raise ValueError("Invalid forward trace or non-forward command")
        intervals = [(b.received_ns - a.received_ns) / 1e9 for a, b in zip(steps, steps[1:])]
        if not all(0 < dt <= 0.35 for dt in intervals):
            raise ValueError("Forward trace has a time gap or unordered frames")
        forks = [i for i, step in enumerate(steps) if step.junction]
        if not forks or forks[-1] >= len(steps) - 1:
            raise ValueError("Forward run must have passed a visible Y junction")
        self.throttle = throttle
        self.steps = list(reversed(steps[forks[0]:]))
        # Extra time is only for backing away from an aligned terminal
        # stop. A missing line in a bend must not extend blind cornering.
        self.straight_end = len(self.steps) >= 3 and all(
            not s.junction and abs(s.steering) <= 8 and abs(s.offset) <= 0.40
            and abs(s.heading) <= 16 for s in self.steps[:3])
        self.ends = []
        elapsed = 0.0
        for i in range(len(steps) - 1, forks[0] - 1, -1):
            dt = intervals[min(i, len(intervals) - 1)]
            elapsed += dt * steps[i].throttle / throttle * time_scale
            self.ends.append(elapsed)

    def at(self, elapsed):
        index = bisect_right(self.ends, elapsed)
        return self.steps[index] if index < len(self.steps) else None


def _stem(image, detection, reference):
    """Fit only the common stem below the split, excluding both arms."""
    height, width = image.shape[:2]
    mask = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY) <= detection.threshold
    # Two parallel lines above a single stripe are not a fork. Check
    # that the separation actually grows toward the top of the image.
    gaps = []
    for y in range(0, detection.junction_y + 1, 4):
        runs = _dark_runs(mask[y], max(5, width // 40))
        if len(runs) == 2:
            gaps.append(runs[1][0] - runs[0][1])
    if len(gaps) < 4 or np.median(gaps[:3]) - np.median(gaps[-3:]) < width * 0.035:
        return None
    start = detection.junction_y + int(height * 0.10)
    points = []
    for y in range(start, height, 4):
        runs = _dark_runs(mask[y], max(5, width // 40))
        if len(runs) != 1:
            continue
        a, b = runs[0]
        if b - a < width * 0.32:
            points.append((y, (a + b - 1) / 2))
    if (len(points) < 10 or points[-1][0] < height * 0.94
            or points[-1][0] - points[0][0] < height * 0.25):
        return None
    ys, xs = np.asarray(points).T
    slope, intercept = np.polyfit(ys, xs, 1)
    if np.max(np.abs(xs - (slope * ys + intercept))) > width * 0.04:
        return None
    bottom = float(slope * (height - 1) + intercept)
    offset = 2 * (bottom / (width - 1) - reference)
    return replace(detection, reason="reverse_stem", center_x=bottom, offset=offset,
                   path_offset=offset, path_heading_degrees=degrees(atan(-slope)),
                   path_line=(float(slope * start + intercept), start, bottom, height - 1),
                   path_target=(bottom, height - 1))


class ReverseDetector:
    def __init__(self):
        # Accept a short remainder of tape at the outbound endpoint.
        self.lines = LineDetector(DetectorConfig(roi_top=0.15, min_height_ratio=0.12,
                                                 bottom_gap_ratio=0.07))

    def detect(self, image, branch):
        d = self.lines.detect(image, branch=branch)
        if d.reason == "y_junction":
            return _stem(image, d, self.lines.config.reference_x_fraction) or d
        if d.reason == "selected_branch" and d.single_track:
            # Refit single lines without the forward-only arm direction filter.
            return self.lines.detect(image)
        return d


def _feedback(offset, heading):
    # Backing up reverses yaw response. Correct lateral displacement while
    # damping yaw with the opposite sign to forward heading feedback.
    return 18.0 * offset - 0.85 * heading


def reverse_to_y(camera, detector, path, branch, duration, drive=None, panel=None,
                 debug_dir=None, report=print, acquire_seconds=ENDPOINT_ACQUIRE_SECONDS):
    """Stop on a confirmed aligned stem, loss of vision, or a bounded timeout."""
    if not 0 <= acquire_seconds <= 2:
        raise ValueError("Invalid endpoint acquisition time")
    started = monotonic()
    edges = EdgeTracker()
    first_motion = None
    replay_start = None
    seeking_endpoint = False
    acquire_limit = min(STARTUP_REPLAY_SECONDS, acquire_seconds)
    frames = aligned = 0
    visible_frames = 0
    acquired = False
    last_phase = None
    last_correction = 0.0
    seen_stem = False
    stem_started = None
    recent = deque(maxlen=120)
    reason = "reverse_timeout"
    try:
        while monotonic() - started < duration:
            frame = camera.capture_frame()
            frames += 1
            d = detector.detect(frame.image, branch)
            edge = edges.observe(d, frame.image, frame.received_at_ns)
            now = monotonic()
            age = (monotonic_ns() - frame.received_at_ns) / 1e9
            elapsed = 0 if first_motion is None else now - first_motion
            steering = throttle = None
            stop = None
            phase = "replay"
            correction = 0.0
            visible = d.found and d.near_visible
            visible_frames = visible_frames + 1 if visible else 0
            # Latch acquisition. Later loss cannot restart the grace period.
            if visible_frames >= 2 or d.reason in ("y_junction", "reverse_stem"):
                acquired = True
            if frames == 1 and path.straight_end and d.reason == "no_candidate":
                seeking_endpoint = True
                acquire_limit = acquire_seconds
            # Only start the recorded route after reaching the last camera
            # position that had tape. A single noisy frame cannot start it.
            if replay_start is None and (not seeking_endpoint or acquired):
                replay_start = now
            replay_elapsed = 0.0 if replay_start is None else now - replay_start
            step = path.at(replay_elapsed)
            if not 0 <= age <= MAX_FRAME_AGE_SECONDS:
                stop = "stale_frame"
            elif now - started >= duration:
                stop = "reverse_timeout"
            elif seeking_endpoint and not acquired and elapsed >= acquire_limit:
                stop = "acquisition_timeout"
            elif seeking_endpoint and not acquired and (visible or d.reason == "no_candidate"):
                phase = "endpoint"
                steering = 0.0
                throttle = -path.throttle
            elif not visible:
                if (acquired and not seen_stem and edge.recovery
                        and step is not None and not step.junction):
                    phase = "edge_replay"
                    # Fade the last visual adjustment into the recorded path.
                    correction = last_correction * 0.5
                    steering = step.steering + correction
                    throttle = -path.throttle
                elif edges.recovering:
                    stop = "edge_lost"
                elif acquired or d.reason != "no_candidate":
                    stop = d.reason
                elif step is None:
                    stop = "route_exhausted"
                elif elapsed >= acquire_limit or step.junction:
                    stop = "acquisition_timeout"
                else:
                    # Do not invent a straight segment or advance beyond the
                    # recorded arm while the terminal tape is out of view.
                    phase = "acquire"
                    steering = step.steering
                    throttle = -path.throttle
            elif d.reason == "reverse_stem":
                phase = "align"
                if not seen_stem:
                    stem_started = now
                    seen_stem = True
                # Check both the position at the image bottom and alignment.
                tolerance = min(0.15, d.bbox[2] / (frame.image.shape[1] - 1))
                if abs(d.offset) <= tolerance and abs(d.path_heading_degrees) <= 8:
                    aligned += 1
                    if aligned >= 3:
                        stop = "returned_to_y"
                elif now - stem_started > 1.5:
                    stop = "alignment_timeout"
                else:
                    aligned = 0
                    steering = _feedback(d.offset, d.path_heading_degrees)
                    throttle = -path.throttle
            elif seen_stem:
                stop = "stem_lost"
            elif step is None:
                stop = "route_exhausted"
            else:
                # Retrace curvature in reverse order, retaining steering sign.
                steering = step.steering
                if (visible_frames >= 2 and d.reason == "line" and not step.junction
                        and d.bbox[3] >= frame.height * 0.35):
                    phase = "assist"
                    # A drifting outbound path is a poor reference at the
                    # boundary. Shift lateral feedback toward the tape centre.
                    reference = (1 - edge.strength) * step.offset
                    error = _feedback(d.offset - reference, d.path_heading_degrees - step.heading)
                    correction = max(-10.0, min(10.0, error))
                    steering += correction
                throttle = -path.throttle

            if steering is not None:
                steering = max(-STEERING_LIMIT_DEGREES, min(STEERING_LIMIT_DEGREES, steering))
                if first_motion is None:
                    first_motion = now
                if drive is not None:
                    drive.command(throttle, steering)
            elif drive is not None:
                drive.stop()
            if stop and stop != "returned_to_y":
                phase = "stop"
            sample = dict(frame_id=frame.frame_id, image=frame.image, detection=d,
                          age_seconds=age, steering_degrees=steering,
                          commanded_throttle=throttle, virtual_line_offset=d.offset,
                          reverse=True, aligned_frames=aligned, reverse_phase=phase,
                          edge_strength=edge.strength, edge_recovery=edge.recovery,
                          replay_elapsed=replay_elapsed, motion_elapsed=elapsed,
                          replay_steering=step.steering if step and phase != "endpoint" else None,
                          correction_degrees=correction)
            if panel is not None:
                panel.submit(frame.received_at_ns, sample)
            if debug_dir is not None:
                recent.append(sample)
            if phase != last_phase or frames % 5 == 0 or stop:
                report(f"reverse {frame.frame_id}: {d.reason}, phase={phase}, steering={steering}, "
                       f"throttle={throttle}, aligned={aligned}, "
                       f"motion={elapsed:.2f}s, replay={replay_elapsed:.2f}s")
            last_correction = correction
            last_phase = phase
            if stop:
                reason = stop
                break
    finally:
        if drive is not None:
            drive.stop()
        if debug_dir is not None:
            _write_debug_frames(debug_dir, recent)
    return FollowResult(reason, frames, monotonic() - started)
