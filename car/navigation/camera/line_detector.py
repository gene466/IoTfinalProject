"""Find a dark line in the lower part of a camera frame.

This module only reports image measurements. It never controls the car.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import atan, degrees

import cv2
import numpy as np


@dataclass(frozen=True)
class DetectorConfig:
    roi_top: float = 0.45
    # The centered tape in the 2026-12-19 camera samples is at x=122 of 320.
    reference_x_fraction: float = 122 / 319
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
            "reference_x_fraction",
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
    branch_heading_offset: float | None = None
    junction_y: int | None = None
    path_line: tuple[float, float, float, float] | None = None
    path_target: tuple[float, float] | None = None
    path_heading_degrees: float | None = None
    path_offset: float | None = None
    single_track: bool = False


class LineDetector:
    """Detect a narrow dark line, including one that exits a frame side."""

    def __init__(self, config: DetectorConfig | None = None) -> None:
        self.config = config or DetectorConfig()

    def detect(self, image_rgb: np.ndarray, branch: str | None = None) -> LineDetection:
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
        if branch is not None:
            if branch not in ("left", "right"):
                raise ValueError("branch must be left or right")
            full_mask = gray_full <= threshold
            junction = _find_y_junction(full_mask, roi_top_y, width, height,
                                        threshold, branch,
                                        self.config.reference_x_fraction)
            if junction is not None:
                return junction
            path = _track_selected_branch(full_mask, roi_top_y, width, height,
                                          threshold, branch,
                                          self.config.reference_x_fraction)
            if path is not None:
                return path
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
        offset = _line_offset(center_x, width, self.config.reference_x_fraction)
        pixel_y, pixel_x = np.nonzero(labels == label)
        far_limit, near_limit = np.quantile(pixel_y, (0.25, 0.75))
        path = _path_geometry(
            float(np.median(pixel_y[pixel_y <= far_limit]) + roi_top_y),
            float(np.median(pixel_x[pixel_y <= far_limit])),
            float(np.median(pixel_y[pixel_y >= near_limit]) + roi_top_y),
            float(np.median(pixel_x[pixel_y >= near_limit])),
            height * 0.5, width, height, self.config.reference_x_fraction,
        )
        reason = "line" if near_visible else "line_exits_side"
        return LineDetection(True, near_visible, reason, center_x, offset, bbox,
                             roi_top_y, threshold, corner_direction,
                             path_line=path[0], path_target=path[1],
                             path_heading_degrees=path[2], path_offset=path[3])


def _dark_runs(row: np.ndarray, minimum_width: int) -> list[tuple[int, int]]:
    edges = np.diff(np.pad(row.astype(np.int8), 1))
    starts = np.flatnonzero(edges == 1)
    ends = np.flatnonzero(edges == -1)
    return [(int(start), int(end)) for start, end in zip(starts, ends)
            if end - start >= minimum_width]


def _line_offset(center_x: float, width: int, reference_x_fraction: float) -> float:
    half_width = (width - 1) / 2
    reference_x = (width - 1) * reference_x_fraction
    return max(-1.0, min(1.0, (center_x - reference_x) / half_width))


def _path_geometry(far_y: float, far_x: float, near_y: float, near_x: float,
                   target_y: float, width: int, height: int,
                   reference_x_fraction: float):
    slope = (near_x - far_x) / (near_y - far_y)
    top_x = far_x - slope * far_y
    bottom_x = far_x + slope * (height - 1 - far_y)
    target_x = far_x + slope * (target_y - far_y)
    return ((top_x, 0.0, bottom_x, float(height - 1)),
            (target_x, target_y), degrees(atan(-slope)),
            _line_offset(target_x, width, reference_x_fraction))


def _find_y_junction(mask: np.ndarray, roi_top_y: int, width: int, height: int,
                     threshold: int, branch: str,
                     reference_x_fraction: float) -> LineDetection | None:
    """Find two distant arms that converge on one visible near stem."""
    minimum_width = max(5, int(width * 0.025))
    near_centers = []
    near_widths = []
    for y in range(int(height * 0.83), height, 3):
        runs = _dark_runs(mask[y], minimum_width)
        if len(runs) != 1:
            continue
        start, end = runs[0]
        near_centers.append((start + end - 1) / 2)
        near_widths.append(end - start)
    if len(near_centers) < 5:
        return None
    near_center = float(np.median(near_centers))
    near_width = float(np.median(near_widths))
    if near_width > width * 0.35:
        return None

    split_rows = []
    for y in range(0, int(height * 0.70), 2):
        runs = _dark_runs(mask[y], minimum_width)
        if len(runs) != 2:
            continue
        left, right = runs
        gap = right[0] - left[1]
        if (gap < width * 0.05
                or abs((left[1] + right[0]) / 2 - near_center) > width * 0.25):
            continue
        split_rows.append((y, (left[0] + left[1] - 1) / 2,
                           (right[0] + right[1] - 1) / 2))
    if len(split_rows) < 5 or split_rows[-1][0] < height * 0.04:
        return None
    # Use the farthest reliable rows for a heading estimate, while the stem
    # remains the near-position reference for straight-line correction.
    # Five split rows are enough to accept a fork. Do not use the very
    # same rows for both endpoints (zero vertical span).
    group_size = 2 if len(split_rows) == 5 else max(5, len(split_rows) // 3)
    far_rows = split_rows[:group_size]
    selected = 1 if branch == "left" else 2
    target_x = float(np.median([row[selected] for row in far_rows]))
    near_rows = split_rows[-group_size:]
    path = _path_geometry(
        float(np.median([row[0] for row in far_rows])), target_x,
        float(np.median([row[0] for row in near_rows])),
        float(np.median([row[selected] for row in near_rows])),
        max(0.0, split_rows[-1][0] - height * 0.4),
        width, height, reference_x_fraction,
    )
    half_width = (width - 1) / 2
    return LineDetection(
        True, True, "y_junction", near_center,
        _line_offset(near_center, width, reference_x_fraction),
        (int(near_center - near_width / 2), split_rows[-1][0],
         int(near_width), height - split_rows[-1][0]),
        roi_top_y, threshold, 0,
        (target_x - near_center) / half_width, split_rows[-1][0],
        path_line=path[0], path_target=path[1],
        path_heading_degrees=path[2], path_offset=path[3],
    )


def _track_selected_branch(mask: np.ndarray, roi_top_y: int, width: int,
                           height: int, threshold: int,
                           branch: str,
                           reference_x_fraction: float) -> LineDetection | None:
    """Follow the chosen diagonal after the Y's stem leaves the camera view."""
    points = []
    single_track = True
    minimum_width = max(5, int(width * 0.025))
    for y in range(int(height * 0.3), height, 3):
        runs = _dark_runs(mask[y], minimum_width)
        if not runs:
            continue
        if len(runs) > 1:
            single_track = False
        start, end = runs[0] if branch == "left" else runs[-1]
        if end - start > width * 0.42:
            continue
        points.append((y, (start + end - 1) / 2))
    if (len(points) < 12 or points[-1][0] < height * 0.9
            or points[-1][0] - points[0][0] < height * 0.30):
        return None
    sample_count = max(3, len(points) // 4)
    near_x = float(np.median([x for _, x in points[-sample_count:]]))
    side = -1 if branch == "left" else 1
    points = [(y, x) for y, x in points
              if side * (x - near_x) >= -width * 0.06]
    if (len(points) < 12 or points[-1][0] < height * 0.9
            or points[-1][0] - points[0][0] < height * 0.25):
        return None
    sample_count = max(3, len(points) // 4)
    far = [x for _, x in points[:sample_count]]
    near = [x for _, x in points[-sample_count:]]
    near_x = float(np.median(near))
    far_x = float(np.median(far))
    if side * (far_x - near_x) < -width * 0.06:
        return None
    half_width = (width - 1) / 2
    path = _path_geometry(
        float(np.median([y for y, _ in points[:sample_count]])), far_x,
        float(np.median([y for y, _ in points[-sample_count:]])), near_x,
        height * 0.5, width, height, reference_x_fraction,
    )
    return LineDetection(
        True, True, "selected_branch", near_x,
        _line_offset(near_x, width, reference_x_fraction),
        (int(min(x for _, x in points)), min(y for y, _ in points),
         int(max(x for _, x in points) - min(x for _, x in points) + 1),
         max(y for y, _ in points) - min(y for y, _ in points) + 1),
        roi_top_y, threshold, 0, (far_x - near_x) / half_width,
        path_line=path[0], path_target=path[1],
        path_heading_degrees=path[2], path_offset=path[3], single_track=single_track,
    )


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


def draw_debug(image_rgb: np.ndarray, result: LineDetection,
               reference_x_fraction: float = DetectorConfig.reference_x_fraction) -> np.ndarray:
    """Return an RGB overlay showing the ROI, steering reference, and detection."""
    overlay = image_rgb.copy()
    height, width = overlay.shape[:2]
    cv2.line(
        overlay, (0, result.roi_top_y), (width - 1, result.roi_top_y), (0, 255, 255), 1
    )
    cv2.line(
        overlay, (round((width - 1) * reference_x_fraction), result.roi_top_y),
        (round((width - 1) * reference_x_fraction), height - 1),
        (0, 255, 255), 1
    )
    if result.found:
        if result.path_line is not None:
            x_top, y_top, x_bottom, y_bottom = result.path_line
            cv2.line(overlay, (round(x_top), round(y_top)),
                     (round(x_bottom), round(y_bottom)), (255, 0, 255), 2)
        if result.path_target is not None:
            target_x, target_y = result.path_target
            cv2.circle(overlay, (round(target_x), round(target_y)),
                       5, (0, 255, 255), -1)
        if result.reason != "y_junction":
            x, y, box_width, box_height = result.bbox
            color = (0, 255, 0) if result.near_visible else (255, 165, 0)
            cv2.rectangle(overlay, (x, y),
                          (x + box_width - 1, y + box_height - 1), color, 1)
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
    if result.path_offset is not None:
        path_message = (f"path={result.path_offset:+.2f} "
                        f"heading={result.path_heading_degrees:+.0f}deg")
        cv2.putText(overlay, path_message,
                    (5, min(height - 8, result.roi_top_y + 36)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.42, (255, 0, 255), 1)
    return overlay
