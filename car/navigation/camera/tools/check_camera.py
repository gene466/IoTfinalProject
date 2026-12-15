"""Measure continuous camera capture without saving or showing images."""

import argparse
from math import isfinite
from statistics import median
from time import sleep

from navigation.camera.capture import CameraCapture


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=int, default=60)
    parser.add_argument("--width", type=int, default=320)
    parser.add_argument("--height", type=int, default=240)
    parser.add_argument("--fps", type=float, default=15.0)
    parser.add_argument("--warmup", type=float, default=1.0, help="seconds before measuring")
    args = parser.parse_args()
    if args.frames < 2 or not isfinite(args.warmup) or args.warmup < 0:
        parser.error("--frames must be at least 2 and --warmup must be nonnegative")

    capture_times = []
    sensor_times = []
    with CameraCapture(args.width, args.height, args.fps) as camera:
        sleep(args.warmup)
        for _ in range(args.frames):
            frame = camera.capture_frame()
            capture_times.append(frame.received_at_ns)
            if frame.sensor_timestamp_ns is not None:
                sensor_times.append(frame.sensor_timestamp_ns)

    elapsed_s = (capture_times[-1] - capture_times[0]) / 1e9
    gaps_ms = [(later - earlier) / 1e6 for earlier, later in zip(capture_times, capture_times[1:])]
    print(f"Requested: {args.width}x{args.height} @ {args.fps:g} FPS")
    print(f"Received: {frame.width}x{frame.height}, format={frame.pixel_format}, shape={frame.image.shape}")
    print(f"Frames: {len(capture_times)}, measured FPS: {(len(capture_times) - 1) / elapsed_s:.2f}")
    print(f"Frame gap: median={median(gaps_ms):.1f} ms, max={max(gaps_ms):.1f} ms")
    print(f"Sensor timestamps present: {len(sensor_times)}/{len(capture_times)}")
    print(f"Last exposure: {frame.exposure_us} us, analogue gain: {frame.analogue_gain}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
