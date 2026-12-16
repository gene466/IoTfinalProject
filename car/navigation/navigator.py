"""Run one short line-following attempt from current camera frames."""

from dataclasses import dataclass
from time import monotonic, monotonic_ns


MAX_FRAME_AGE_SECONDS = 0.25


@dataclass(frozen=True)
class FollowResult:
    reason: str
    frames: int
    elapsed_seconds: float


def follow_line(camera, detector, controller, duration: float, throttle: float,
                drive=None, report=print) -> FollowResult:
    """Steer while the near black line is visible; stop on any failed frame."""
    started = monotonic()
    frames = 0
    try:
        while monotonic() - started < duration:
            frame = camera.capture_frame()
            frames += 1
            detection = detector.detect(frame.image)
            age = (monotonic_ns() - frame.received_at_ns) / 1e9
            if age < 0 or age > MAX_FRAME_AGE_SECONDS:
                report(f"frame {frame.frame_id}: stale ({age:.3f} s); stopped")
                return FollowResult("stale_frame", frames, monotonic() - started)
            if monotonic() - started >= duration:
                return FollowResult("duration_complete", frames, monotonic() - started)
            if not detection.found or not detection.near_visible:
                report(f"frame {frame.frame_id}: {detection.reason}; stopped")
                return FollowResult(detection.reason, frames, monotonic() - started)
            steering = controller.update(detection.offset)
            if drive is not None:
                drive.command(throttle, steering)
            if frames == 1 or frames % 5 == 0:
                report(f"frame {frame.frame_id}: offset={detection.offset:+.2f}, "
                       f"steering={steering:+.1f} deg")
        return FollowResult("duration_complete", frames, monotonic() - started)
    finally:
        if drive is not None:
            drive.stop()
