"""Find a dark line in the lower part of a camera frame.

This module only reports image measurements. It never controls the car.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class DetectorConfig:
    roi_top: float = 0.45
    max_dark_ratio: float = 0.65
    min_height_ratio: float = 0.45
    max_mean_width_ratio: float = 0.25
    bottom_gap_ratio: float = 0.12
    max_side_gap_ratio: float = 0.50
    min_area: int = 25
    ambiguity_ratio: float = 0.75

    def __post_init__(self) -> None:
        for name in (
            "roi_top",
            "max_dark_ratio",
            "min_height_ratio",
            "max_mean_width_ratio",
            "bottom_gap_ratio",
            "max_side_gap_ratio",
            "ambiguity_ratio",
        ):
            value = getattr(self, name)
            if not 0 < value < 1:
                raise ValueError(f"{name} must be between 0 and 1")
        if self.min_area < 1:
            raise ValueError("min_area must be positive")


@dataclass(frozen=True)
class LineDetection:
    found: bool
    near_visible: bool
    reason: str
    center_x: float | None
    offset: float | None
    bbox: tuple[int, int, int, int] | None
    roi_top_y: int
    threshold: int
    corner_direction: int = 0


class LineDetector:
    """Detect a narrow dark line, including one that exits a frame side."""

    def __init__(self, config: DetectorConfig | None = None) -> None:
        self.config = config or DetectorConfig()

    def detect(self, image_rgb: np.ndarray) -> LineDetection:
        if (
            image_rgb.ndim != 3
            or image_rgb.shape[2] != 3
            or image_rgb.dtype != np.uint8
            or min(image_rgb.shape[:2]) < 32
        ):
            raise ValueError("image_rgb must be an HxWx3 uint8 image of at least 32x32")

        height, width = image_rgb.shape[:2]
        roi_top_y = int(height * self.config.roi_top)
        gray_full = cv2.cvtColor(image_rgb, cv2.COLOR_RGB2GRAY)
        gray = gray_full[roi_top_y:]
        roi_height = gray.shape[0]
        otsu_threshold, _ = cv2.threshold(
            gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU
        )
        background = float(np.median(gray))
        threshold = max(1, int(min(otsu_threshold, background * self.config.max_dark_ratio)))
        mask = np.where(gray <= threshold, 255, 0).astype(np.uint8)
        far_threshold = max(threshold, int(background * 0.55))
        corner_direction = _find_corner_direction(gray_full <= far_threshold)

        count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        candidates: list[tuple[float, int, tuple[int, int, int, int]]] = []
        for label in range(1, count):
            x, y, box_width, box_height, area = map(int, stats[label])
            bottom_gap = roi_height - (y + box_height)
            near_visible = bottom_gap <= roi_height * self.config.bottom_gap_ratio
            exits_side = x == 0 or x + box_width >= width
            acceptable_gap = near_visible or (
                exits_side and bottom_gap <= roi_height * self.config.max_side_gap_ratio
            )
            if (
                area < self.config.min_area
                or box_height < roi_height * self.config.min_height_ratio
                or area / box_height > width * self.config.max_mean_width_ratio
                or box_width > box_height * 1.8
                or not acceptable_gap
            ):
                continue
            score = box_height * min(area / box_height, 8)
            candidates.append((score, label, (x, y + roi_top_y, box_width, box_height)))

        candidates.sort(reverse=True)
        if not candidates:
            return LineDetection(False, False, "no_candidate", None, None, None,
                                 roi_top_y, threshold, corner_direction)
        if len(candidates) > 1 and candidates[1][0] >= candidates[0][0] * self.config.ambiguity_ratio:
            return LineDetection(False, False, "ambiguous", None, None, None,
                                 roi_top_y, threshold, corner_direction)

        _, label, bbox = candidates[0]
        _, box_y, _, box_height = bbox
        bottom_gap = height - (box_y + box_height)
        near_visible = bottom_gap <= roi_height * self.config.bottom_gap_ratio
        if near_visible:
            sample_top = int(roi_height * 0.7)
        else:
            sample_top = box_y - roi_top_y + int(box_height * 0.8)
        near_pixels = np.nonzero(labels[sample_top:] == label)[1]
        if near_pixels.size == 0:
            return LineDetection(False, False, "no_near_pixels", None, None, None,
                                 roi_top_y, threshold, corner_direction)
        center_x = float(np.median(near_pixels))
        half_width = (width - 1) / 2
        offset = (center_x - half_width) / half_width
        reason = "line" if near_visible else "line_exits_side"
        return LineDetection(True, near_visible, reason, center_x, offset, bbox,
                             roi_top_y, threshold, corner_direction)


def _find_corner_direction(dark: np.ndarray) -> int:
    """Find a far horizontal branch that extends from the near tape."""
    height, width = dark.shape
    counts = dark.sum(axis=1)
    first = np.argmax(dark, axis=1)
    last = width - 1 - np.argmax(dark[:, ::-1], axis=1)
    near = dark[int(height * 0.7):]
    near_x = np.nonzero(near)[1]
    if near_x.size == 0:
        return 0
    near_center = float(np.median(near_x))
    near_width = float(np.median(counts[int(height * 0.7):]))
    span = last - first + 1
    # A distant branch is only a few pixels thick, but spans far more
    # horizontally than the near straight tape. The width comparison keeps
    # a wide straight tape at the image edge from looking like a corner.
    substantial = ((counts >= width * 0.075)
                   & (span >= width * 0.22)
                   & (span >= near_width * 1.7))
    rows = np.arange(height)
    # Ignore a branch at the horizon: on this camera it can still be far
    # beyond the vehicle's turning point and should not start a turn yet.
    search = (rows >= height * 0.22) & (rows < height * 0.75)
    right = (search & substantial & (first > width * 0.45)
             & (last >= width * 0.8)
             & (abs(first - near_center) < width * 0.14))
    left = (search & substantial & (last < width * 0.55)
            & (first <= width * 0.2)
            & (abs(last - near_center) < width * 0.14))

    def has_run(matches: np.ndarray) -> bool:
        return bool(np.any(np.convolve(matches.astype(np.uint8),
                                      np.ones(3, dtype=np.uint8), mode="valid") >= 3))

    right_corner = has_run(right)
    left_corner = has_run(left)
    if right_corner == left_corner:
        return 0
    return 1 if right_corner else -1


def draw_debug(image_rgb: np.ndarray, result: LineDetection) -> np.ndarray:
    """Return an RGB overlay showing the ROI, image center, and detection."""
    overlay = image_rgb.copy()
    height, width = overlay.shape[:2]
    cv2.line(
        overlay, (0, result.roi_top_y), (width - 1, result.roi_top_y), (0, 255, 255), 1
    )
    cv2.line(
        overlay, (width // 2, result.roi_top_y), (width // 2, height - 1),
        (0, 255, 255), 1
    )
    if result.found:
        x, y, box_width, box_height = result.bbox
        color = (0, 255, 0) if result.near_visible else (255, 165, 0)
        cv2.rectangle(overlay, (x, y), (x + box_width - 1, y + box_height - 1), color, 1)
        line_bottom = height - 1 if result.near_visible else y + box_height - 1
        cv2.line(
            overlay, (int(round(result.center_x)), result.roi_top_y),
            (int(round(result.center_x)), line_bottom), color, 1
        )
        message = f"{result.reason} offset={result.offset:+.2f}"
    else:
        message = result.reason
    if result.corner_direction:
        message += " corner=R" if result.corner_direction > 0 else " corner=L"
    if not result.found:
        text_color = (255, 0, 0)
    else:
        text_color = (0, 255, 0) if result.near_visible else (255, 165, 0)
    cv2.putText(
        overlay, message, (5, min(height - 8, result.roi_top_y + 18)),
        cv2.FONT_HERSHEY_SIMPLEX, 0.45, text_color, 1
    )
    return overlay
