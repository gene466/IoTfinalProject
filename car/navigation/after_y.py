"""Maneuvers starting at a stopped, possibly off-centre Y junction."""

from collections import deque
from math import isfinite
from time import monotonic, monotonic_ns

from navigation.actuators.drive import STEERING_LIMIT_DEGREES
from navigation.camera.line_detector import DetectorConfig, LineDetector
from navigation.controller import SteeringController
from navigation.navigator import (FollowResult, MAX_FRAME_AGE_SECONDS, _write_debug_frames,
                                  follow_line, recovery_steering)
from navigation.reverse import ReturnPath, reverse_feedback


def _enter_branch(camera, branch, duration, *, throttle=0.10, kp=30.0,
                  left_turn_scale=1.15, drive=None, panel=None, debug_dir=None,
                  report=print, junction_image=None, stop_on_center=False):
    if duration is not None and (not isfinite(duration) or duration <= 0):
        raise ValueError("Invalid branch duration")
    if not 0.09 <= throttle <= 0.15 or not 0 < kp <= 60:
        raise ValueError("Invalid branch throttle or gain")
    if not 0.8 <= left_turn_scale <= 1.5:
        raise ValueError("Invalid left turn scale")
    detector = LineDetector(DetectorConfig(allow_distant_fork=True))
    controller = SteeringController(kp=kp, kd=kp * 0.02)
    return follow_line(camera, detector, controller, duration, throttle, branch=branch,
                       from_y=True, drive=drive, panel=panel, debug_dir=debug_dir,
                       left_turn_scale=left_turn_scale, report=report, junction_image=junction_image,
                       stop_on_center=stop_on_center)


def enter_left_branch(camera, duration, **options) -> FollowResult:
    """Reacquire the junction and follow its left arm forward."""
    return _enter_branch(camera, "left", duration, **options)


def enter_center_branch(camera, duration, **options) -> FollowResult:
    """Reacquire the junction and follow its center arm forward."""
    return _enter_branch(camera, "center", duration, **options)


def enter_right_branch(camera, duration, **options) -> FollowResult:
    """Reacquire the junction and follow its right arm forward."""
    return _enter_branch(camera, "right", duration, **options)


def reverse_to_start(camera, path: ReturnPath, duration, *, drive=None, panel=None,
                     debug_dir=None, report=print) -> FollowResult:
    """Back along the stem, estimating the start from the outbound approach."""
    if duration is not None and (not isfinite(duration) or duration <= 0):
        raise ValueError("Invalid reverse duration")
    duration = float("inf") if duration is None else duration
    detector = LineDetector(DetectorConfig(allow_distant_fork=True))
    recent = deque(maxlen=120)
    started = monotonic()
    frames = 0
    last_x = None
    stem_start_ns = None
    stem_duration_ns = round(path.stem_seconds * 1e9)
    reason = "reverse_timeout"
    try:
        if not path.stem_seconds:
            return FollowResult("missing_stem_route", 0, 0.0)
        while monotonic() - started < duration:
            frame = camera.capture_frame()
            frames += 1
            d = detector.detect(frame.image, branch="stem")
            now = monotonic()
            now_ns = monotonic_ns()
            age = (now_ns - frame.received_at_ns) / 1e9
            fork = d.reason == "y_junction"
            offset = d.offset
            stop = None
            steering = throttle = None
            if not 0 <= age <= MAX_FRAME_AGE_SECONDS:
                stop = "stale_frame"
            elif now - started >= duration:
                stop = "reverse_timeout"
            elif frames == 1 and not fork:
                stop = "junction_lost"
            elif fork and d.stem_line is None and last_x is None:
                # With only the V visible, pan the front camera towards the
                # merge in reverse. Never use either arm as a stem heading.
                if now - started >= 1.25:
                    stop = "stem_acquisition_timeout"
                else:
                    phase = "seek_stem"
                    offset = d.junction_offset
                    steering = -recovery_steering(offset)
                    throttle = -path.stem_throttle
            elif (not d.found or not d.near_visible or d.reason not in ("y_junction", "line")
                  or d.path_heading_degrees is None or (not fork and last_x is None)
                  or (last_x is not None and abs(d.center_x - last_x) > frame.image.shape[1] * 0.25)):
                stop = "stem_lost"
            else:
                # The first single line after a measured stem corresponds
                # to the last pre-fork frame on the outbound recording.
                if not fork and stem_start_ns is None:
                    stem_start_ns = now_ns
                if stem_start_ns is not None and now_ns - stem_start_ns >= stem_duration_ns:
                    stop = "stem_lost" if fork else "start_estimated"
                else:
                    last_x = d.center_x
                    phase = "align_stem" if fork else "back_to_start"
                    steering = reverse_feedback(offset, d.path_heading_degrees)
                    if fork and abs(offset) > 0.22:
                        # Increase lateral correction while preserving yaw damping.
                        steering += 40.0 * (offset - (0.22 if offset > 0 else -0.22))
                    throttle = -path.stem_throttle

            if stop:
                reason = stop
                phase = "stop"
                if drive is not None:
                    drive.stop()
            else:
                steering = max(-STEERING_LIMIT_DEGREES, min(STEERING_LIMIT_DEGREES, steering))
                if drive is not None:
                    drive.command(throttle, steering)
            sample = dict(frame_id=frame.frame_id, image=frame.image, detection=d,
                          age_seconds=age, steering_degrees=steering, commanded_throttle=throttle,
                          virtual_line_offset=offset, after_y="home", reverse=True,
                          reverse_phase=phase, stem_seconds=path.stem_seconds,
                          stem_elapsed=0.0 if stem_start_ns is None else (now_ns - stem_start_ns) / 1e9)
            if panel is not None:
                panel.submit(frame.received_at_ns, sample)
            if debug_dir is not None:
                recent.append(sample)
            if frames == 1 or frames % 5 == 0 or stop:
                report(f"home {frame.frame_id}: {d.reason}, phase={phase}, "
                       f"steering={steering}, throttle={throttle}")
            if stop:
                break
    finally:
        if drive is not None:
            drive.stop()
        if debug_dir is not None:
            _write_debug_frames(debug_dir, recent)
    return FollowResult(reason, frames, monotonic() - started)
