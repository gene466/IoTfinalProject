"""Backtrack one driven branch using the outbound trace and front camera."""

from bisect import bisect_right
from collections import deque
from pathlib import Path
import json
from time import monotonic, monotonic_ns

from navigation.actuators.drive import STEERING_LIMIT_DEGREES
from navigation.camera.line_detector import LineDetector, DetectorConfig
from navigation.edge import EdgeTracker
from navigation.navigator import (ENTRY_LIMIT_SECONDS, FollowResult, MAX_FRAME_AGE_SECONDS,
                                  RouteStep, _write_debug_frames, recovery_steering)


# The forward-facing camera may see only floor just beyond the tape end.
STARTUP_REPLAY_SECONDS = 0.5
ENDPOINT_ACQUIRE_SECONDS = 1.25
TRIDENT_SEARCH_SECONDS = 0.5
REVERSE_TO_FORWARD = 0.18 / 0.15
EDGE_STEERING = 10.0
TRACK_THROTTLE = 0.15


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
        if not 0.09 <= throttle <= 0.2 or not 0.5 <= time_scale <= 2:
            raise ValueError("Invalid reverse throttle or time scale")
        if len(steps) < 3:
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
        # The branch replay ends at the fork. Keep the approach separately:
        # each outbound command held until the next frame, including the
        # interval immediately before the first sighting of the Y.
        self.stem_throttle = min(throttle, TRACK_THROTTLE)
        approach = sum(intervals[i] * steps[i].throttle for i in range(forks[0]))
        self.stem_seconds = approach * REVERSE_TO_FORWARD * time_scale / self.stem_throttle
        self.steps = list(reversed(steps[forks[0]:]))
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
                                                 bottom_gap_ratio=0.07, allow_distant_fork=True))

    def detect(self, image, branch):
        return self.lines.detect(image, branch=branch)


def reverse_feedback(offset, heading):
    # Backing up reverses yaw response. Correct lateral displacement while
    # damping yaw with the opposite sign to forward heading feedback.
    return 18.0 * offset - 0.85 * heading


def reverse_to_y(camera, detector, path, branch, duration, drive=None, panel=None,
                 debug_dir=None, report=print, acquire_seconds=ENDPOINT_ACQUIRE_SECONDS,
                 *, from_center=False):
    """Stop on a visible Y junction, loss of vision, or a bounded timeout."""
    if not 0 <= acquire_seconds <= 2:
        raise ValueError("Invalid endpoint acquisition time")
    duration = float("inf") if duration is None else duration
    if from_center:
        if branch != "center":
            raise ValueError("Center alignment must reverse along the center branch")
        duration = min(duration, ENTRY_LIMIT_SECONDS)
    throttle_limit = path.stem_throttle if from_center else path.throttle
    partial_fork_at = None
    started = monotonic()
    edges = EdgeTracker()
    first_motion = None
    replay_start = None
    seeking_endpoint = False
    acquire_limit = min(STARTUP_REPLAY_SECONDS, acquire_seconds)
    frames = 0
    visible_frames = 0
    acquired = False
    last_phase = None
    recent = deque(maxlen=120)
    reason = "reverse_timeout"
    junction_image = None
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
            if visible_frames >= 2 or d.reason == "y_junction":
                acquired = True
            if not from_center and frames == 1 and path.straight_end and d.reason == "no_candidate":
                seeking_endpoint = True
                acquire_limit = acquire_seconds
            # Only start the recorded route after reaching the last camera
            # position that had tape. A single noisy frame cannot start it.
            if not from_center and replay_start is None and (not seeking_endpoint or acquired):
                replay_start = now
            replay_elapsed = 0.0 if replay_start is None else now - replay_start
            # The outbound replay belongs to the original arm. From the
            # aligned middle stripe, use live reverse feedback immediately.
            step = None if from_center else path.at(replay_elapsed)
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
            elif partial_fork_at is not None and now - partial_fork_at >= TRIDENT_SEARCH_SECONDS:
                stop = "trident_not_found"
            elif from_center and d.reason == "y_junction" and len(d.arms) != 3:
                # A clipped prong can make the trident look like a V briefly.
                # Never dispatch the next action on this partial view.
                if partial_fork_at is None:
                    partial_fork_at = now
                if not d.near_visible:
                    stop = "trident_not_found"
                else:
                    phase = "seek_trident"
                    steering = -recovery_steering(d.junction_offset)
                    throttle = -throttle_limit
            elif d.found and d.reason == "y_junction":
                phase = "arrived"
                stop = "returned_to_y"
                junction_image = frame.image.copy()
            elif not visible:
                if acquired and edge.recovery in ("partial", "fragment"):
                    # A confirmed same-side stripe is still visible, even if
                    # replay ended. EdgeTracker bounds this by PARTIAL_SECONDS.
                    phase = "edge_replay"
                    steering = -edge.side * EDGE_STEERING
                    throttle = -throttle_limit
                elif (acquired and edge.recovery == "hold"
                      and step is not None and not step.junction):
                    phase = "edge_replay"
                    steering = 0.0
                    throttle = -path.throttle
                elif edges.recovering:
                    stop = "edge_lost"
                elif from_center or acquired or d.reason != "no_candidate":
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
            elif d.reason not in ("line", "selected_branch"):
                stop = d.reason
            else:
                if step is None:
                    phase = "track"
                    steering = reverse_feedback(d.offset, d.path_heading_degrees)
                else:
                    steering = step.steering
                    if visible_frames >= 2:
                        phase = "assist"
                if phase in ("assist", "track"):
                    # In reverse, right steering pans the front camera left.
                    # Release outward steering as the tape moves toward the
                    # edge. Never amplify it to chase a timed reference pose.
                    if steering * edge.side > 0:
                        steering *= max(0.0, 1.0 - edge.outward_rate)
                    target = -edge.side * EDGE_STEERING
                    if edge.side * (steering - target) > 0:
                        steering += edge.strength * (target - steering)
                throttle = -TRACK_THROTTLE if phase == "track" and not from_center else -throttle_limit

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
                          reverse=True, reverse_phase=phase,
                          edge_strength=edge.strength, edge_recovery=edge.recovery,
                          replay_elapsed=replay_elapsed, motion_elapsed=elapsed,
                          replay_steering=step.steering if step and phase != "endpoint" else None,
                          correction_degrees=correction)
            if from_center:
                sample["after_y"] = "center"
            if panel is not None:
                panel.submit(frame.received_at_ns, sample)
            if debug_dir is not None:
                recent.append(sample)
            if phase != last_phase or frames % 5 == 0 or stop:
                report(f"reverse {frame.frame_id}: {d.reason}, phase={phase}, steering={steering}, "
                       f"throttle={throttle}, "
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
    return FollowResult(reason, frames, monotonic() - started, junction_image)
