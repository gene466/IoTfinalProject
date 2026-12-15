"""Capture labeled camera frames and metadata without driving the car."""

import argparse
from datetime import datetime
import json
from math import isfinite
from pathlib import Path
import re
from time import sleep

from navigation.camera.capture import CameraCapture


DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parents[3] / "data" / "raw_images"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", required=True, help="label such as centered, left, or no_line")
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--width", type=int, default=320)
    parser.add_argument("--height", type=int, default=240)
    parser.add_argument("--fps", type=float, default=15.0)
    parser.add_argument("--interval", type=float, default=0.5, help="seconds between saved frames")
    parser.add_argument("--warmup", type=float, default=1.0, help="seconds before first frame")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", args.scenario):
        parser.error("--scenario may contain letters, digits, hyphens, and underscores only")
    if (
        args.count < 1
        or not isfinite(args.interval)
        or args.interval < 0
        or not isfinite(args.warmup)
        or args.warmup < 0
    ):
        parser.error("--count must be positive; --interval and --warmup must be nonnegative")

    camera_capture = CameraCapture(args.width, args.height, args.fps)

    stamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S_%f")
    session_dir = args.output_dir / f"{args.scenario}_{stamp}"
    session_dir.mkdir(parents=True, exist_ok=False)

    session = {
        "scenario": args.scenario,
        "requested_width": args.width,
        "requested_height": args.height,
        "requested_fps": args.fps,
        "count": args.count,
        "interval_seconds": args.interval,
        "pixel_format": CameraCapture.PIXEL_FORMAT,
        "created_at": datetime.now().astimezone().isoformat(),
    }
    (session_dir / "session.json").write_text(json.dumps(session, indent=2) + "\n", encoding="utf-8")

    with (session_dir / "frames.jsonl").open("w", encoding="utf-8") as log:
        with camera_capture as camera:
            sleep(args.warmup)
            for index in range(1, args.count + 1):
                filename = f"frame_{index:04d}.jpg"
                frame = camera.capture_frame(save_to=session_dir / filename)
                record = {
                    "filename": filename,
                    "frame_id": frame.frame_id,
                    "recorded_at": datetime.now().astimezone().isoformat(),
                    "width": frame.width,
                    "height": frame.height,
                    "pixel_format": frame.pixel_format,
                    "sensor_timestamp_ns": frame.sensor_timestamp_ns,
                    "received_at_ns": frame.received_at_ns,
                    "exposure_us": frame.exposure_us,
                    "analogue_gain": frame.analogue_gain,
                    "metadata": frame.metadata,
                }
                log.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
                log.flush()
                print(f"{index}/{args.count}: {session_dir / filename}")
                if index < args.count:
                    sleep(args.interval)

    print(f"Saved dataset: {session_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
