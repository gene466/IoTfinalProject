"""Run one short line-following attempt from current camera frames."""

from collections import deque
from dataclasses import asdict, dataclass, field, replace
from enum import Enum
import json
from math import atan2, copysign, degrees
from pathlib import Path
from time import monotonic, monotonic_ns

from navigation.actuators.drive import STEERING_LIMIT_DEGREES
from navigation.edge import Edge, EdgeTracker

MAX_FRAME_AGE_SECONDS = 0.25
CORNER_STEERING_DEGREES = 30.0
CORNER_TIMEOUT_SECONDS = 4.0
CORNER_LINE_LOSS_SECONDS = 0.5
CORNER_MIN_TURN_SECONDS = 1.5
BRANCH_THROTTLE_LIMIT = 0.10
ALIGNMENT_DEGREES = 10.0
REJOIN_OFFSET = 0.22
REJOIN_LOSS_SECONDS = 0.55
FORK_STALL_SECONDS = 2.0
ENTRY_LIMIT_SECONDS = 15.0
COMMITTED_TURN_SECONDS = 3
COMMITTED_BLIND_SECONDS = 0.35
UNCERTAIN_BRANCH_SECONDS = 0.75


def approach_offset(fork):
    """Aim between the near stem and the merge, independent of the chosen arm."""
    if fork.stem_line is None:
        return fork.junction_offset
    return 0.65 * fork.offset + 0.35 * fork.junction_offset


def _center_approach(fork):
    """Preview the middle stripe only when it continues the measured stem."""
    if (fork.stem_line is None or not fork.near_visible or len(fork.arms) != 3
            or fork.path_offset is None or fork.path_heading_degrees is None):
        return approach_offset(fork)
    x1, y1, x2, y2 = fork.stem_line
    stem_heading = degrees(atan2(x1 - x2, y2 - y1))
    if abs(stem_heading - fork.path_heading_degrees) > ALIGNMENT_DEGREES:
        return approach_offset(fork)
    return 0.75 * fork.junction_offset + 0.25 * fork.path_offset


def _stem_reference(fork, height):
    """Give the stripe tracker the incoming stem, never an outgoing arm."""
    if not fork.near_visible or fork.stem_line is None:
        return None
    x1, y1, x2, y2 = fork.stem_line
    if y2 <= y1:
        return None
    slope = (x2 - x1) / (y2 - y1)
    top = x1 - slope * y1
    bottom = top + slope * (height - 1)
    return replace(fork, reason="line", path_line=(top, 0, bottom, height - 1))


def recovery_steering(offset):
    # Reach full lock at half a normalised offset (~80 px at 320 px).
    return STEERING_LIMIT_DEGREES * max(-1.0, min(1.0, 2.0 * offset))


def _center_arm_offset(detection):
    heading = detection.path_heading_degrees or 0.0
    # The middle arm can point either way in the image. Look farther along
    # steep tape instead of steering toward the near end shared with the stem.
    preview = copysign(min(0.40, max(0.0, abs(heading) - ALIGNMENT_DEGREES) / 75), heading)
    return max(-1.0, min(1.0, detection.path_offset + preview))


def _center_arm_reachable(fork, height):
    return (fork is not None and fork.near_visible and fork.path_offset is not None
            and (fork.merge_y if fork.merge_y is not None else fork.junction_y) >= height * 0.60)


class ForkPhase(Enum):
    APPROACH = "approach"
    REJOIN = "rejoin"
    SEEK_ARM = "seek_arm"
    TRACK_ARM = "track_arm"
    RECENTER = "recenter"
    VERIFY = "verify"
    TURN = "turn"
    SETTLE = "settle"
    ALIGNED = "aligned"

    @property
    def low_gain(self):
        return self in (ForkPhase.SETTLE, ForkPhase.ALIGNED)


def _left_entry_offset(detection, control_offset, scale):
    """Keep a right-shifted stem from cancelling a confirmed left arm."""
    heading = detection.path_heading_degrees
    arm = detection.branch_heading_offset
    if heading is None or heading >= -ALIGNMENT_DEGREES or arm is None or arm >= 0:
        return control_offset
    # Both offsets share the same calibrated reference. Subtracting them
    # measures the turn relative to the visible stem (or near arm).
    relative = detection.path_offset - detection.offset
    if relative >= 0:
        return control_offset
    # Fade out as the arm straightens, leaving ordinary recentering intact.
    weight = min(1.0, (-heading - ALIGNMENT_DEGREES) / 20.0)
    target = max(-1.0, min(detection.path_offset, relative) * scale)
    return control_offset + weight * (target - control_offset)


@dataclass(frozen=True)
class FollowResult:
    reason: str
    frames: int
    elapsed_seconds: float
    junction_image: object = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class RouteStep:
    received_ns: int
    steering: float
    throttle: float
    junction: bool
    offset: float
    heading: float


def follow_line(camera, detector, controller, duration: float | None, throttle: float,
                drive=None, report=print, debug_dir: Path | None = None,
                corner_line_loss_seconds: float = CORNER_LINE_LOSS_SECONDS,
                branch: str | None = None, panel=None, left_turn_scale: float = 1.15,
                route=None, from_y: bool = False, junction_image=None,
                stop_on_center: bool = False) -> FollowResult:
    """Follow tape with bounded edge recovery on a requested branch."""
    if from_y and branch not in ("left", "center", "right"):
        raise ValueError("Starting from a junction requires an outgoing branch")
    duration = float("inf") if duration is None else duration
    maintain_branch = from_y or branch == "center"
    center_entry = from_y and branch == "center"
    if stop_on_center and not center_entry:
        raise ValueError("Center alignment requires entering center from the junction")
    center_frames = 0
    side = {"left": -1, "center": 0, "right": 1}.get(branch, 0)
    started = monotonic()
    frames = 0
    corner_direction = 0
    corner_started = 0.0
    corner_last_visible = 0.0
    reacquired_frames = 0
    edges = EdgeTracker()
    phase = ForkPhase.REJOIN if from_y else ForkPhase.APPROACH
    aligned_frames = 0
    last_fork = None
    last_fork_at = None
    rejoin_line = None
    entry_pending = from_y
    progress_at = None
    best_depth, best_error = -1.0, float("inf")
    rejoin_seen_at = None
    rejoin_offset = 0.0
    seed_close = False
    center_missing_since = None
    fork_frames = 0
    commit_started = None
    commit_last_visible = None
    commit_matches = 0
    commit_x = None
    last_branch_x = None
    last_track = None
    last_track_at = None
    last_steering = 0.0
    recovering_track = False
    last_frame_ns = None
    recent = deque(maxlen=120) if debug_dir is not None else None
    sample = None

    def duration_result():
        reason = "duration_complete"
        if stop_on_center or (from_y and not phase.low_gain):
            reason = "branch_timeout"
        return FollowResult(reason, frames, monotonic() - started)

    try:
        if from_y and junction_image is not None:
            seed = detector.detect(junction_image, branch=branch, rejoin=True)
            if seed.reason == "y_junction":
                last_fork, last_fork_at, fork_frames = seed, started, 1
                rejoin_seen_at, rejoin_offset = started, (_center_approach(seed) if center_entry else approach_offset(seed))
                rejoin_line = _stem_reference(seed, junction_image.shape[0])
                seed_close = (seed.near_visible and seed.junction_y >= 0.75 * junction_image.shape[0]
                              and seed.path_offset is not None)
                if seed_close:
                    last_steering = recovery_steering(
                        _center_arm_offset(seed) if center_entry else seed.path_offset)
        while monotonic() - started < duration:
            frame = camera.capture_frame()
            frames += 1
            previous_path = None
            if maintain_branch:
                previous_path = last_track
                if previous_path is None and phase is not ForkPhase.REJOIN:
                    previous_path = last_fork
            if previous_path is not None and previous_path.path_line is not None:
                if center_entry and phase is ForkPhase.TURN and previous_path is last_fork:
                    detection = detector.detect(frame.image, branch=branch,
                                                previous_path=previous_path, rejoin=True)
                else:
                    detection = detector.detect(frame.image, branch=branch, previous_path=previous_path)
            elif phase is ForkPhase.REJOIN:
                detection = detector.detect(frame.image, branch=branch, rejoin=True)
            elif branch is not None:
                detection = detector.detect(frame.image, branch=branch)
            else:
                detection = detector.detect(frame.image)
            if (center_entry and last_fork is not None and last_fork.path_line is not None
                    and detection.reason != "y_junction"):
                if phase is ForkPhase.REJOIN and _center_arm_reachable(last_fork, frame.image.shape[0]):
                    matched = detector.detect(frame.image, branch=branch, previous_path=last_fork)
                    if matched.found and matched.near_visible and matched.reason != "y_junction":
                        previous_path, detection = last_fork, matched
                elif (previous_path is last_track and last_track is not None
                      and not phase.low_gain and not recovering_track and not detection.found):
                    junction = detector.detect(frame.image, branch=branch, previous_path=last_fork, rejoin=True)
                    if junction.reason == "y_junction" and junction.path_offset is not None:
                        detection = junction
                        last_track = last_track_at = None
            if (phase is ForkPhase.REJOIN and previous_path is None and rejoin_line is not None
                    and detection.reason in ("selected_branch", "ambiguous")):
                detection = detector.detect(frame.image, branch=branch, previous_path=rejoin_line)
            edge = (edges.observe(detection, frame.image, frame.received_at_ns)
                    if branch is not None else Edge())
            age = (monotonic_ns() - frame.received_at_ns) / 1e9
            sample = None
            if recent is not None or panel is not None:
                sample = {"frame_id": frame.frame_id, "image": frame.image,
                          "detection": detection, "age_seconds": age,
                          "steering_degrees": None}
                if from_y:
                    sample.update(after_y=branch, branch=branch, fork_phase=phase.value)
                if recent is not None:
                    recent.append(sample)
            if age < 0 or age > MAX_FRAME_AGE_SECONDS:
                report(f"frame {frame.frame_id}: stale ({age:.3f} s); stopped")
                return FollowResult("stale_frame", frames, monotonic() - started)
            if monotonic() - started >= duration:
                return duration_result()
            now = monotonic()
            previous_phase = phase
            route_heading = getattr(detection, "path_heading_degrees", None)
            fork_visible = detection.found and detection.reason == "y_junction"
            close_fork = fork_visible and detection.junction_y >= 0.75 * frame.image.shape[0]
            visible_tape = (detection.found and detection.near_visible
                            and (detection.reason == "line" or
                                 (detection.reason == "selected_branch" and rejoin_line is not None))
                            and detection.path_offset is not None)
            if branch == "center" and close_fork and detection.path_offset is None:
                if center_missing_since is None:
                    center_missing_since = now
            elif visible_tape or (fork_visible and detection.path_offset is not None):
                center_missing_since = None
            if center_missing_since is not None and now - center_missing_since > REJOIN_LOSS_SECONDS:
                return FollowResult("branch_geometry_lost", frames, now - started)
            tracked = (last_track is not None and detection.found and detection.near_visible
                       and not fork_visible)
            matched_center = (center_entry and previous_path is not None
                              and previous_path.path_line is not None
                              and detection.found and detection.near_visible and not fork_visible)
            if commit_started is not None and fork_visible:
                # Resume visual guidance instead of continuing a fixed turn.
                commit_started = None
                commit_matches = 0
                commit_x = None
                recovering_track = False
                phase = ForkPhase.REJOIN
                last_branch_x = None
                aligned_frames = 0
                controller.reset_error()
            if phase is ForkPhase.REJOIN:
                if fork_visible:
                    last_fork = detection
                    last_fork_at = now
                    rejoin_seen_at, rejoin_offset = now, (_center_approach(detection) if center_entry else approach_offset(detection))
                    rejoin_line = _stem_reference(detection, frame.image.shape[0])
                    seed_close = False
                    fork_frames += 1
                    centred = (abs(detection.junction_offset) <= REJOIN_OFFSET
                               and abs(approach_offset(detection)) <= REJOIN_OFFSET)
                    if (detection.near_visible and detection.path_offset is not None
                            and (close_fork or centred or
                                 (center_entry and _center_arm_reachable(detection, frame.image.shape[0])))):
                        phase = ForkPhase.TURN
                        controller.reset_error()
                elif matched_center:
                    phase = ForkPhase.TURN
                    last_branch_x = detection.center_x
                    controller.reset_error()
                elif visible_tape:
                    rejoin_offset = 0.35 * detection.offset + 0.65 * detection.path_offset
                    rejoin_line, rejoin_seen_at = detection, now
                    fork_frames = 0
                    seed_close = False
                elif rejoin_seen_at is None or now - rejoin_seen_at > REJOIN_LOSS_SECONDS:
                    return FollowResult("junction_lost", frames, now - started)
                elif (seed_close or
                      (fork_frames >= 2 and last_fork.path_heading_degrees is not None
                       and side * last_fork.path_heading_degrees >= 25
                       and side * last_fork.path_offset > 0)):
                    # The selected arm was confirmed before the merge disappeared.
                    phase = ForkPhase.TURN
                    commit_started = now
                    commit_last_visible = last_fork_at
                    controller.reset_error()
                    report(f"frame {frame.frame_id}: committed {branch} turn after junction loss")
            elif (branch is not None and fork_visible and commit_started is None
                  and detection.path_offset is not None):
                if phase is not ForkPhase.TURN:
                    controller.reset_error()
                phase = ForkPhase.TURN
                aligned_frames = 0
            # A visible fork refreshes line visibility even on a stationary car.
            # Bound entry independently of the overall run and camera watchdog.
            if entry_pending:
                if phase is ForkPhase.ALIGNED and not stop_on_center:
                    entry_pending = False
                elif now - started >= ENTRY_LIMIT_SECONDS:
                    return FollowResult("branch_timeout", frames, now - started)
                elif fork_visible:
                    depth = (detection.merge_y if detection.merge_y is not None
                             else detection.junction_y) / frame.image.shape[0]
                    error = abs(detection.junction_offset)
                    if depth >= best_depth + 0.04 or error <= best_error - 0.08:
                        best_depth = max(best_depth, depth)
                        best_error = min(best_error, error)
                        progress_at = now
                    elif now - progress_at >= FORK_STALL_SECONDS:
                        return FollowResult("junction_stalled", frames, now - started)
                elif phase is not ForkPhase.REJOIN:
                    best_depth, best_error = -1.0, float("inf")
            if (maintain_branch and phase is ForkPhase.TURN
                    and commit_started is None and fork_visible):
                last_fork = detection
                last_fork_at = now
            if (from_y and phase is ForkPhase.TURN and commit_started is None
                    and not fork_visible and not (detection.found and detection.near_visible)
                    and last_fork is not None and last_fork.path_heading_degrees is not None):
                commit_started = now
                # A recently tracked arm is fresher than the original fork.
                commit_last_visible = (last_track_at if center_entry and last_track_at is not None
                                       else last_fork_at)
                recovering_track = abs(last_fork.path_heading_degrees) < 25
                controller.reset_error()
                report(f"frame {frame.frame_id}: committed {branch} turn")
            dt = (1 / 15 if last_frame_ns is None else
                  max(1 / 30, min(0.25, (frame.received_at_ns - last_frame_ns) / 1e9)))
            last_frame_ns = frame.received_at_ns
            hint = detection.corner_direction if branch is None else 0
            if (corner_direction == 0 and hint != 0
                    and detection.found and detection.near_visible):
                corner_direction = hint
                corner_started = monotonic()
                corner_last_visible = corner_started
                report(f"frame {frame.frame_id}: corner "
                       f"{'right' if hint > 0 else 'left'}; turning")
            elif corner_direction != 0:
                if monotonic() - corner_started > CORNER_TIMEOUT_SECONDS:
                    report(f"frame {frame.frame_id}: corner timeout; stopped")
                    return FollowResult("corner_timeout", frames, monotonic() - started)
                if detection.found and detection.near_visible:
                    corner_last_visible = monotonic()
                elif monotonic() - corner_last_visible > corner_line_loss_seconds:
                    report(f"frame {frame.frame_id}: corner line lost; stopped")
                    return FollowResult("corner_line_lost", frames, monotonic() - started)
                if (monotonic() - corner_started >= CORNER_MIN_TURN_SECONDS
                        and hint == 0 and detection.found and detection.near_visible
                        and abs(detection.offset) < 0.45):
                    reacquired_frames += 1
                    if reacquired_frames >= 3:
                        corner_direction = 0
                        reacquired_frames = 0
                        report(f"frame {frame.frame_id}: line reacquired after corner")
                else:
                    reacquired_frames = 0

            width = frame.image.shape[1]
            if from_y and last_track is not None and not tracked and commit_started is None:
                commit_started, commit_last_visible = now, last_track_at
                commit_matches, commit_x = 0, None
                recovering_track = phase.low_gain
                controller.reset_error()
            if commit_started is not None:
                if now - commit_started >= COMMITTED_TURN_SECONDS:
                    return FollowResult("committed_turn_timeout", frames, now - started)
                # Only accept a continuous, near-centred line consistent with
                # the requested arm. A random line is not sufficient.
                heading = detection.path_heading_degrees
                candidate = (detection.found and detection.near_visible
                             and (detection.reason == "line" or tracked) and heading is not None
                             and detection.offset is not None and abs(detection.offset) <= 0.35
                             and abs(heading) <= 20 and detection.center_x is not None)
                if candidate:
                    if commit_x is None or abs(detection.center_x - commit_x) <= frame.image.shape[1] * 0.15:
                        commit_matches += 1
                    else:
                        commit_matches = 1
                    commit_x = detection.center_x
                else:
                    commit_matches = 0
                    commit_x = None
                # An offset arm still gives us steering information before
                # the three centred frames required to finish the retry.
                arm = (side != 0 and detection.found and detection.near_visible
                       and detection.reason in ("line", "selected_branch")
                       and heading is not None and side * heading >= -10
                       and detection.path_offset is not None
                       and side * detection.path_offset > 0)
                continuous = (last_branch_x is not None and detection.near_visible
                              and detection.reason in ("line", "selected_branch")
                              and abs(detection.center_x - last_branch_x) <= width * 0.25
                              and heading is not None and detection.path_offset is not None)
                if arm or candidate or continuous or tracked or matched_center:
                    commit_last_visible = now
                    last_branch_x = detection.center_x
                loss_limit = (UNCERTAIN_BRANCH_SECONDS if detection.reason == "branch_uncertain"
                              else COMMITTED_BLIND_SECONDS)
                if now - commit_last_visible > loss_limit:
                    return FollowResult("committed_turn_line_lost", frames, now - started)
                phase = ForkPhase.SEEK_ARM
                virtual_line_offset = float(side)
                steering = (last_steering if recovering_track or side == 0
                            else side * min(30.0, STEERING_LIMIT_DEGREES))
                if center_entry and last_track is None and last_fork is not None:
                    virtual_line_offset = _center_arm_offset(last_fork)
                    steering = recovery_steering(virtual_line_offset)
                commanded_throttle = min(throttle, BRANCH_THROTTLE_LIMIT)
                if candidate:
                    phase = ForkPhase.VERIFY
                    virtual_line_offset = detection.offset
                    steering = controller.update(virtual_line_offset, dt=dt, unwind=True, tracking=True)
                elif matched_center and abs(heading) > 20:
                    phase = ForkPhase.TRACK_ARM
                    virtual_line_offset = _center_arm_offset(detection)
                    steering = recovery_steering(virtual_line_offset)
                elif (arm or continuous) and side * heading > 20:
                    phase = ForkPhase.TRACK_ARM
                    # A steep arm may cross the reference at the look-ahead
                    # row while the vehicle is still pointing across it.
                    preview = side * min(0.30, (abs(heading) - 20) / 100)
                    virtual_line_offset = max(-1.0, min(1.0, detection.path_offset + preview))
                    steering = recovery_steering(virtual_line_offset)
                    commanded_throttle = throttle
                elif arm or continuous or tracked or matched_center:
                    # The line can cross the camera centre before the car
                    # straightens. Allow countersteering on the same stripe.
                    phase = ForkPhase.RECENTER
                    virtual_line_offset = 0.55 * detection.offset + 0.45 * detection.path_offset
                    steering = recovery_steering(virtual_line_offset)
                    if abs(virtual_line_offset) > 0.35:
                        commanded_throttle = throttle
                if commit_matches >= 3:
                    phase = ForkPhase.ALIGNED
                    last_branch_x = detection.center_x
                    commit_started = None
                    commit_x = None
                    commit_matches = 0
                    recovering_track = False
                    controller.reset_error()
                    report(f"frame {frame.frame_id}: committed turn reacquired line")
            elif phase is ForkPhase.REJOIN:
                virtual_line_offset = rejoin_offset
                steering = recovery_steering(virtual_line_offset)
                commanded_throttle = (throttle if fork_visible and center_missing_since is None
                                      else min(throttle, BRANCH_THROTTLE_LIMIT))
                if center_entry and (not fork_visible or not detection.near_visible
                                     or detection.path_offset is None or abs(steering) >= 20):
                    commanded_throttle = min(throttle, BRANCH_THROTTLE_LIMIT)
            elif (phase is ForkPhase.APPROACH and branch == "center" and fork_visible
                  and detection.path_offset is None and detection.stem_line is not None):
                virtual_line_offset = approach_offset(detection)
                steering = recovery_steering(virtual_line_offset)
                commanded_throttle = min(throttle, BRANCH_THROTTLE_LIMIT)
                x1, y1, x2, y2 = detection.stem_line
                route_heading = degrees(atan2(x1 - x2, y2 - y1))
            elif corner_direction != 0:
                steering = corner_direction * CORNER_STEERING_DEGREES
                commanded_throttle = throttle
            elif edge.recovery:
                # Never change arms or use a derivative across missing frames.
                aligned_frames = 0
                controller.reset_error()
                virtual_line_offset = edge.side * 0.90
                steering = controller.update(virtual_line_offset, dt=dt, unwind=True,
                                             tracking=True, edge=1.0)
                commanded_throttle = min(throttle, BRANCH_THROTTLE_LIMIT)
            else:
                if not detection.found or not detection.near_visible:
                    reason = "edge_lost" if edges.recovering else detection.reason
                    report(f"frame {frame.frame_id}: {reason}; stopped")
                    return FollowResult(reason, frames, monotonic() - started)
                if phase is not ForkPhase.APPROACH and (detection.reason == "line" or edges.recovering):
                    center_x = getattr(detection, "center_x", None)
                    if (not tracked and (last_branch_x is None or center_x is None
                            or abs(center_x - last_branch_x) > frame.image.shape[1] * 0.25)):
                        report(f"frame {frame.frame_id}: selected branch lost; phase={phase.value}, "
                               f"reason={detection.reason}, x={last_branch_x}->{center_x}; stopped")
                        return FollowResult("selected_branch_lost", frames,
                                            monotonic() - started)
                    # For a return run leave a visible segment for the front
                    # camera instead of driving until all evidence disappears.
                    if ((route is not None or from_y) and phase.low_gain and detection.reason == "line"
                            and detection.bbox[3] <= frame.height * 0.46
                            and abs(detection.offset) < 0.35
                            and abs(detection.path_heading_degrees) <= 15):
                        reason = "center_not_aligned" if stop_on_center else "short_line"
                        return FollowResult(reason, frames, monotonic() - started)
                virtual_line_offset = getattr(detection, "path_offset", None)
                if virtual_line_offset is None:
                    if branch is not None and detection.reason != "line":
                        report(f"frame {frame.frame_id}: branch geometry lost; stopped")
                        return FollowResult("branch_geometry_lost", frames,
                                            monotonic() - started)
                    virtual_line_offset = detection.offset
                exiting = phase is not ForkPhase.APPROACH and detection.reason != "y_junction"
                if exiting and phase is not ForkPhase.ALIGNED:
                    # The stem at a Y is not the selected arm. Only use the
                    # near position once the fork itself is out of view.
                    # Blend only to unwind. Never weaken a stronger correction
                    # already requested by the look-ahead point.
                    blended = 0.6 * virtual_line_offset + 0.4 * detection.offset
                    if side == 0 or side * blended < side * virtual_line_offset:
                        virtual_line_offset = blended
                    heading = detection.path_heading_degrees
                    single = (tracked or detection.reason == "line"
                              or getattr(detection, "single_track", False))
                    aligned = (single and heading is not None and abs(heading) <= ALIGNMENT_DEGREES
                               and abs(detection.offset) <= 0.25)
                    aligned_frames = aligned_frames + 1 if aligned else 0
                    # Latch once the arm straightens or the car has already
                    # turned past it. A later swing must not restore turn gain.
                    if (single and heading is not None
                            and (side * heading if side else abs(heading)) <= ALIGNMENT_DEGREES):
                        phase = ForkPhase.SETTLE
                if center_entry and phase is ForkPhase.TURN:
                    virtual_line_offset = _center_arm_offset(detection)
                displaced_fork = (from_y and detection.reason == "y_junction"
                                  and abs(detection.junction_offset) > REJOIN_OFFSET)
                if (branch == "left" and phase is ForkPhase.TURN and not displaced_fork
                        and detection.branch_heading_offset is not None):
                    virtual_line_offset = _left_entry_offset(
                        detection, virtual_line_offset, left_turn_scale)
                # Do not amplify the turn when the far tape is already
                # heading back toward the reference.
                outward = (edge.side * virtual_line_offset > 0
                           and edge.side * (virtual_line_offset - detection.offset) >= -0.04)
                risk = edge.strength if outward else 0.0
                if risk:
                    target = edge.side * 0.90
                    if edge.side * (target - virtual_line_offset) > 0:
                        virtual_line_offset += risk * 0.6 * (target - virtual_line_offset)
                steering = controller.update(virtual_line_offset, dt=dt, unwind=exiting,
                                             tracking=phase.low_gain, edge=risk)
                if aligned_frames >= 3:
                    phase = ForkPhase.ALIGNED
                    aligned_frames = 0
                    controller.reset_error()
                    report(f"frame {frame.frame_id}: branch complete; following single line")
                if detection.reason == "y_junction":
                    heading = getattr(detection, "path_heading_degrees", None)
                    if heading is not None:
                        preview = 1.0 - detection.junction_y / frame.image.shape[0]
                        steering += 0.12 * preview * heading
                        steering = max(-STEERING_LIMIT_DEGREES,
                                       min(STEERING_LIMIT_DEGREES, steering))
                if phase is not ForkPhase.APPROACH:
                    last_branch_x = getattr(detection, "center_x", None)
                commanded_throttle = throttle
                # A zero crossing during oscillation is not a stable straight.
                if (from_y and not (center_entry and phase is ForkPhase.TURN)
                        and phase is not ForkPhase.ALIGNED and not fork_visible
                        and abs(detection.offset) > 0.35
                        and detection.offset * virtual_line_offset > 0):
                    # A straight arm can still be far beside the vehicle.
                    # Do not let the ordinary exit gain cap prevent capture.
                    steering = recovery_steering(virtual_line_offset)
                elif phase.low_gain or edge.strength > 0 or (center_entry and phase is ForkPhase.TURN):
                    commanded_throttle = min(throttle, BRANCH_THROTTLE_LIMIT)
                elif phase is not ForkPhase.APPROACH:
                    turn_throttle = min(throttle, BRANCH_THROTTLE_LIMIT)
                    turn_fraction = min(1.0, abs(steering) / 20.0)
                    commanded_throttle -= (throttle - turn_throttle) * turn_fraction
            if stop_on_center:
                # A straight stem during rejoin, or a tracked stripe with other
                # arms still alongside it, is not a place to reverse direction.
                straight = (phase in (ForkPhase.SETTLE, ForkPhase.VERIFY, ForkPhase.ALIGNED)
                            and detection.reason == "line" and detection.near_visible
                            and abs(detection.offset) <= 0.25
                            and abs(detection.path_heading_degrees) <= ALIGNMENT_DEGREES)
                center_frames = center_frames + 1 if straight else 0
                if center_frames >= 3:
                    if sample is not None:
                        sample["fork_phase"] = "aligned"
                    return FollowResult("center_aligned", frames, now - started)
            if (maintain_branch and phase not in (ForkPhase.APPROACH, ForkPhase.REJOIN)
                    and not fork_visible and detection.found and detection.near_visible
                    and detection.path_line is not None
                    and (commit_started is None or phase in (ForkPhase.TRACK_ARM, ForkPhase.RECENTER,
                                                            ForkPhase.VERIFY))):
                last_track, last_track_at = detection, now
            if detection.found:
                last_steering = steering
            if sample is not None:
                sample["edge_recovery"] = edge.recovery
                sample["edge_strength"] = edge.strength
                if edge.recovery:
                    sample["route_offset"] = edge.offset
                    sample["route_heading"] = edge.heading
                elif route_heading is not None and detection.path_heading_degrees is None:
                    sample["route_heading"] = route_heading
                sample["branch"] = branch
                sample["exit_tracking"] = phase.low_gain
                sample["fork_phase"] = phase.value
                sample["steering_degrees"] = steering
                sample["commanded_throttle"] = commanded_throttle
                sample["virtual_line_offset"] = (virtual_line_offset
                                                 if corner_direction == 0 else None)
            if drive is not None:
                drive.command(commanded_throttle, steering)
            if route is not None:
                route.append(RouteStep(
                    frame.received_at_ns, steering, commanded_throttle,
                    fork_visible,
                    edge.offset if edge.recovery else detection.offset,
                    edge.heading if edge.recovery else route_heading))
            if panel is not None:
                panel.submit(frame.received_at_ns, sample)
                sample = None
            if frames == 1 or frames % 5 == 0 or edge.recovery or (from_y and phase != previous_phase):
                offset_text = "none" if detection.offset is None else f"{detection.offset:+.2f}"
                branch_text = "" if branch is None else f", branch={branch}, phase={phase.value}"
                path_text = ""
                if branch is not None:
                    path_text = f", control_offset={virtual_line_offset:+.2f}"
                    if detection.path_offset is not None:
                        path_text += f", path_offset={detection.path_offset:+.2f}"
                    heading = getattr(detection, "path_heading_degrees", None)
                    if heading is not None:
                        path_text += f", heading={heading:+.0f} deg"
                report(f"frame {frame.frame_id}: offset={offset_text}, "
                       f"steering={steering:+.1f} deg, throttle={commanded_throttle:.2f}, "
                       f"corner={corner_direction}, exit_tracking={phase.low_gain}"
                       f"{branch_text}{path_text}, recovery={edge.recovery or 'none'}, reason={detection.reason}")
        return duration_result()
    finally:
        if drive is not None:
            drive.stop()
        if panel is not None and sample is not None:
            # Early returns (including line loss) still need the final image.
            panel.submit(frame.received_at_ns, sample)
        if recent is not None:
            _write_debug_frames(debug_dir, recent)


def _write_debug_frames(directory: Path, samples) -> None:
    """Write the recent overlays only after the motor has stopped."""
    import cv2

    from navigation.camera.line_detector import draw_debug

    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "results.jsonl").open("w", encoding="utf-8") as log:
        for sample in samples:
            name = f"frame_{sample['frame_id']:04d}.jpg"
            raw_name = f"raw_{name}"
            bgr_raw = cv2.cvtColor(sample["image"], cv2.COLOR_RGB2BGR)
            success, encoded = cv2.imencode(".jpg", bgr_raw)
            if not success:
                raise RuntimeError(f"Cannot encode debug image: {raw_name}")
            (directory / raw_name).write_bytes(encoded.tobytes())
            overlay = draw_debug(sample["image"], sample["detection"])
            bgr = cv2.cvtColor(overlay, cv2.COLOR_RGB2BGR)
            success, encoded = cv2.imencode(".jpg", bgr)
            if not success:
                raise RuntimeError(f"Cannot encode debug image: {name}")
            (directory / name).write_bytes(encoded.tobytes())
            record = {key: value for key, value in sample.items()
                      if key not in {"image", "detection"}}
            record["detection"] = asdict(sample["detection"])
            log.write(json.dumps(record, ensure_ascii=False) + "\n")
