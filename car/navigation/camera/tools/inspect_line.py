"""Run the line detector on saved photos and write debug overlays and JSONL results."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path

import cv2
import numpy as np

from navigation.camera.line_detector import DetectorConfig, LineDetector, draw_debug


DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parents[3] / "data" / "line_debug"


def read_rgb(path: Path) -> np.ndarray:
    encoded = np.frombuffer(path.read_bytes(), dtype=np.uint8)
    decoded = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    if decoded is None:
        raise ValueError(f"Cannot decode image: {path}")
    return cv2.cvtColor(decoded, cv2.COLOR_BGR2RGB)


def write_rgb(path: Path, image: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    bgr = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
    ok, encoded = cv2.imencode(".jpg", bgr)
    if not ok:
        raise RuntimeError(f"Cannot encode overlay: {path}")
    path.write_bytes(encoded.tobytes())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="a JPEG or a directory of JPEGs")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument(
        "--roi-top", type=float, default=0.45,
        help="fraction of image height above the detection region"
    )
    args = parser.parse_args()
    if not args.input.exists():
        parser.error(f"Input does not exist: {args.input}")
    try:
        detector = LineDetector(DetectorConfig(roi_top=args.roi_top))
    except ValueError as error:
        parser.error(str(error))

    if args.input.is_file():
        paths = [args.input]
    else:
        paths = sorted(
            path for path in args.input.rglob("*")
            if path.is_file() and path.suffix.lower() in {".jpg", ".jpeg"}
        )
    if not paths:
        parser.error("No JPEG images found")

    input_root = args.input.resolve()
    output_root = args.output_dir.resolve()
    if args.input.is_dir() and (output_root == input_root or input_root in output_root.parents):
        parser.error("--output-dir must be outside --input to avoid processing overlays again")
    args.output_dir.mkdir(parents=True, exist_ok=True)

    with (args.output_dir / "results.jsonl").open("w", encoding="utf-8") as log:
        for path in paths:
            image = read_rgb(path)
            result = detector.detect(image)
            relative = path.relative_to(args.input) if args.input.is_dir() else Path(path.name)
            overlay_path = args.output_dir / relative
            write_rgb(overlay_path, draw_debug(image, result))
            record = {"source": str(path), "overlay": str(overlay_path), **asdict(result)}
            log.write(json.dumps(record, ensure_ascii=False) + "\n")
            print(f"{path}: {result.reason}, offset={result.offset}")
    print(f"Saved overlays and results in {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
