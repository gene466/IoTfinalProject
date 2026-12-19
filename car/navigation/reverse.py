"""Backtrack one driven branch using the outbound trace and front camera."""

from bisect import bisect_right
from collections import deque
from dataclasses import replace
from math import atan, degrees
from pathlib import Path
import json
from time import monotonic, monotonic_ns

from navigation.actuators.drive import STEERING_LIMIT_DEGREES
from navigation.camera.line_detector import LineDetector, DetectorConfig
from navigation.edge import EdgeTracker
from navigation.navigator import FollowResult, MAX_FRAME_AGE_SECONDS, RouteStep, _write_debug_frames


# The forward-facing camera may see only floor just beyond the tape end.
STARTUP_REPLAY_SECONDS = 0.5
ENDPOINT_ACQUIRE_SECONDS = 1.25
REVERSE_TO_FORWARD = 0.18 / 0.15
EDGE_STEERING = 10.0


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

    def __init__(self, steps, throttle, time_scale=1.0, extra_seconds=0.45):
        if not 0 <= extra_seconds <= 1:
            raise ValueError("Invalid extra reverse time")
        if not 0.09 <= throttle <= 0.18 or not 0.5 <= time_scale <= 2:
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
        # Use only contiguous straight approach history for the extra travel.
        approach = 0.0
        for i in reversed(range(forks[0])):
            s = steps[i]
            if abs(s.steering) > 10 or abs(s.heading) > 16 or abs(s.offset) > 0.4:
                break
            approach += intervals[i] * s.throttle * REVERSE_TO_FORWARD / throttle * time_scale
        self.extra = min(extra_seconds, approach) if approach >= 0.2 else 0.0
        # Extra time is only for backing away from an aligned terminal
        # stop. A missing line in a bend must not extend blind cornering.
        self.straight_end = len(self.steps) >= 3 and all(
            not s.junction and abs(s.steering) <= 8 and abs(s.offset) <= 0.40
            and abs(s.heading) <= 16 for s in self.steps[:3])
        self.ends = []
        elapsed = 0.0
        for i in range(len(steps) - 1, forks[0] - 1, -1):
            dt = intervals[min(i, len(intervals) - 1)]
            elapsed += dt * steps[i].throttle * REVERSE_TO_FORWARD / throttle * time_scale
            self.ends.append(elapsed)

    def at(self, elapsed):
        index = bisect_right(self.ends, elapsed)
        return self.steps[index] if index < len(self.steps) else None


class ReverseDetector:
    def __init__(self):
        # Accept a short remainder of tape at the outbound endpoint.
        self.lines = LineDetector(DetectorConfig(roi_top=0.15, min_height_ratio=0.12,
                                                 bottom_gap_ratio=0.07))

    def detect(self, image, branch):
        d = self.lines.detect(image, branch=branch)
        if d.stem_line is not None:
            x1, y1, x2, y2 = d.stem_line
            slope = (x2 - x1) / (y2 - y1)
            height, width = image.shape[:2]
            bottom = x2 + slope * (height - 1 - y2)
            offset = 2 * (bottom / (width - 1) - self.lines.config.reference_x_fraction)
            return replace(d, reason="reverse_stem", center_x=bottom, offset=offset,
                           path_offset=offset, path_heading_degrees=degrees(atan(-slope)),
                           path_line=d.stem_line, path_target=(bottom, height - 1))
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
    seen_stem = False
    stem_started = None
    extra_started = brake_started = None
    target_y = None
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
            elif brake_started is not None:
                if not visible or d.reason != "reverse_stem":
                    stop = "stem_lost"
                elif now - brake_started < 0.35:
                    phase = "brake"
                elif now - brake_started > 1.85:
                    stop = "alignment_timeout"
                else:
                    phase = "correct"
                    tolerance = min(0.15, d.bbox[2] / (frame.image.shape[1] - 1))
                    if (d.junction_y >= target_y and abs(d.offset) <= tolerance
                            and abs(d.path_heading_degrees) <= 8):
                        aligned += 1
                        if aligned >= 3:
                            stop = "returned_to_y"
                    elif d.junction_y >= frame.height * 0.60:
                        stop = "alignment_limit"
                    else:
                        aligned = 0
                        steering = max(-18, min(18, 30 * d.offset + 0.65 * d.path_heading_degrees))
                        throttle = 0.10
            elif extra_started is not None and not visible:
                stop = "approach_lost"
            elif not visible:
                if acquired and not seen_stem and edge.recovery in ("partial", "fragment"):
                    # A confirmed same-side stripe is still visible, even if
                    # replay ended. EdgeTracker bounds this by PARTIAL_SECONDS.
                    phase = "edge_replay"
                    steering = -edge.side * EDGE_STEERING
                    throttle = -path.throttle
                elif (acquired and not seen_stem and edge.recovery == "hold"
                      and step is not None and not step.junction):
                    phase = "edge_replay"
                    steering = 0.0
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
            elif path.extra and (d.reason == "reverse_stem" or step is None or seen_stem):
                if extra_started is None:
                    extra_started = now
                if d.reason == "reverse_stem" and not seen_stem:
                    seen_stem = True
                    target_y = min(d.junction_y, frame.height * 0.50)
                if seen_stem and d.reason != "reverse_stem":
                    stop = "stem_lost"
                elif now - extra_started >= path.extra or (seen_stem and d.junction_y <= frame.height * 0.30):
                    if seen_stem:
                        phase = "brake"
                        brake_started = now
                    else:
                        stop = "route_exhausted"
                elif d.reason not in ("line", "y_junction", "reverse_stem") or edge.strength:
                    stop = "approach_lost"
                else:
                    phase = "extend"
                    steering = max(-10, min(10, _feedback(d.offset, d.path_heading_degrees))) if seen_stem else 0.0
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
                if visible_frames >= 2 and d.reason == "line":
                    phase = "assist"
                    # In reverse, right steering pans the front camera left.
                    # Release outward steering as the tape moves toward the
                    # edge. Never amplify it to chase a timed reference pose.
                    if steering * edge.side > 0:
                        steering *= max(0.0, 1.0 - edge.outward_rate)
                    target = -edge.side * EDGE_STEERING
                    if edge.side * (steering - target) > 0:
                        steering += edge.strength * (target - steering)
                throttle = -path.throttle

            if steering is not None:
                steering = max(-STEERING_LIMIT_DEGREES, min(STEERING_LIMIT_DEGREES, steering))
                if step is not None and phase in ("assist", "edge_replay"):
                    correction = steering - step.steering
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
