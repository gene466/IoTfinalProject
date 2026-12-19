"""Measure tape geometry, including both arms and the optional stem of a fork.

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
    allow_distant_fork: bool = False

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
    arms: tuple[tuple[float, int, float, int], ...] = ()
    stem_line: tuple[float, int, float, int] | None = None
    junction_offset: float | None = None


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
            if branch not in ("left", "right", "stem"):
                raise ValueError("branch must be left, right or stem")
            full_mask = gray_full <= threshold
            rows = _tape_rows(full_mask)
            reference = self.config.reference_x_fraction
            fork = _fork(rows, full_mask, threshold, branch, reference,
                         self.config.allow_distant_fork)
            if fork is not None:
                return fork
            arm = _separate_arm(rows, width, height, threshold, branch, reference)
            if arm is not None:
                return arm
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


@dataclass(frozen=True)
class TapeFit:
    """Horizontal position as a function of image row, with observed support."""
    slope: float
    intercept: float
    first: int
    last: int
    width: float

    def x(self, y):
        return self.slope * y + self.intercept

    @property
    def segment(self):
        return self.x(self.first), self.first, self.x(self.last), self.last


def _fit_tape(samples, width, min_span):
    if len(samples) < 5 or samples[-1][0] - samples[0][0] < min_span:
        return None
    y, x, widths = np.asarray(samples).T
    # Reject clipped tips and isolated blobs before the final least-squares fit.
    slope, intercept = np.polyfit(y, x, 1)
    good = np.abs(x - (slope * y + intercept)) <= width * 0.04
    if good.sum() < max(5, len(samples) * 0.8) or np.ptp(y[good]) < min_span:
        return None
    if not good.all():
        slope, intercept = np.polyfit(y[good], x[good], 1)
    return TapeFit(float(slope), float(intercept), int(y[good][0]), int(y[good][-1]),
                   float(np.median(widths[good])))


def _tape_rows(mask):
    """Extract all horizontal runs once, retaining their full-frame coordinates."""
    width = mask.shape[1]
    step = 2
    edges = np.diff(np.pad(mask[::step].astype(np.int8), ((0, 0), (1, 1))), axis=1)
    rows, starts = np.nonzero(edges == 1)
    _, ends = np.nonzero(edges == -1)
    spans = ends - starts
    valid = spans >= max(5, int(width * 0.025))
    result = {}
    for row, x, span in zip(rows[valid].tolist(), starts[valid].tolist(), spans[valid].tolist()):
        result.setdefault(row * step, []).append((x, x + span))
    return result


def _sample(y, run):
    a, b = run
    return y, (a + b - 1) / 2, b - a


def _fork(rows, full_mask, threshold, branch, reference, allow_distant):
    """Find two converging arms and their merge. The stem is optional."""
    height, width = full_mask.shape
    pairs = [(y, runs[0], runs[1]) for y, runs in rows.items()
             if len(runs) == 2 and runs[1][0] - runs[0][1] >= width * 0.01]
    if len(pairs) < 5:
        return None
    split = pairs[-1][0]
    # An actual fork must join into the same stripe just below the gap.
    gap_x = (pairs[-1][1][1] + pairs[-1][2][0]) / 2
    merged = [_sample(y, runs[0]) for y, runs in rows.items()
              if y > split and len(runs) == 1 and runs[0][1] - runs[0][0] < width * 0.60]
    if (not merged or merged[0][0] - split > height * 0.06
            or abs(merged[0][1] - gap_x) > merged[0][2] / 2
            or merged[-1][0] < height * (0.45 if allow_distant else 0.93)):
        return None
    near_visible = merged[-1][0] >= height * 0.93
    # A coincident dark patch below two unrelated marks is not a merge.
    # Only look below the last gap so an upper crossbar cannot connect them.
    _, labels = cv2.connectedComponents(full_mask[split:].astype(np.uint8))
    join = labels[0, pairs[-1][1][1] - 1]
    if (labels[0, pairs[-1][2][0]] != join
            or labels[merged[-1][0] - split, round(merged[-1][1])] != join):
        return None
    arms = []
    for idx in (1, 2):
        # One arm can start outside the camera. Fit its visible interior,
        # never the centre of a stripe truncated at the image boundary.
        samples = [_sample(row[0], row[idx]) for row in pairs
                   if row[idx][0] > 0 and row[idx][1] < width]
        fit = _fit_tape(samples, width, height * 0.035)
        if fit is None:
            return None
        arms.append(fit)
    left, right = arms
    convergence = left.slope - right.slope
    if convergence <= 0.15:
        return None
    cross_y = (right.intercept - left.intercept) / convergence
    bottom = height if near_visible else merged[-1][0]
    if not split - 2 <= cross_y <= bottom + (left.width + right.width) / convergence:
        return None

    # Below the join, only a long, distinct common stripe can establish
    # vehicle alignment. A broad V at the bottom is valid for choosing an arm.
    stem_rows = [row for row in merged if row[0] >= cross_y and row[2] < width * 0.32]
    stem = _fit_tape(stem_rows, width, height * 0.25)
    if stem is not None and stem.last < height * 0.94:
        stem = None
    near_x = float(np.median([row[1] for row in merged[-5:]]))
    near_width = stem.width if stem else merged[-1][2]
    if branch == "stem":
        # A close V has a merge but no measurable stem heading yet.
        chosen = stem
        target_y = height * 0.5
    else:
        chosen = left if branch == "left" else right
        target_y = max(0.0, split - height * 0.4)
    path = (None, None, None, None)
    heading_offset = None
    if chosen is not None:
        # Keep the target on the measured segment when its top is clipped.
        if chosen.first > height * 0.08:
            target_y = max(target_y, chosen.first)
        path = _path_geometry(chosen.first, chosen.x(chosen.first), chosen.last,
                              chosen.x(chosen.last), target_y, width, height, reference)
        if branch != "stem":
            heading_offset = (chosen.x(chosen.first) - near_x) / ((width - 1) / 2)
    return LineDetection(
        True, near_visible, "y_junction", near_x, _line_offset(near_x, width, reference),
        (round(near_x - near_width / 2), split, round(near_width), bottom - split),
        0, threshold, branch_heading_offset=heading_offset,
        junction_y=split, path_line=path[0], path_target=path[1],
        path_heading_degrees=path[2], path_offset=path[3],
        arms=(left.segment, right.segment), stem_line=stem.segment if stem else None,
        junction_offset=_line_offset(left.x(cross_y), width, reference),
    )


def _separate_arm(rows, width, height, threshold, branch, reference):
    """After the join leaves the frame, select a visible, continuous stripe."""
    points = []
    multiple = False
    for y, runs in rows.items():
        if y < height * 0.30:
            continue
        multiple |= len(runs) > 1
        point = _sample(y, runs[0 if branch == "left" else -1])
        if point[2] < width * 0.42:
            points.append(point)
    if not points or points[-1][0] < height * 0.90:
        return None
    # Follow a connected run from the bottom upwards. Do not splice another
    # arm into the fit where the requested arm leaves the field of view.
    start = len(points) - 1
    while start:
        y, x, w = points[start]
        prev_y, prev_x, prev_w = points[start - 1]
        if y - prev_y > height * 0.05 or abs(x - prev_x) > (w + prev_w) / 2:
            break
        start -= 1
    fit = _fit_tape(points[start:], width, height * 0.30)
    if fit is None or fit.last < height * 0.90:
        return None
    near_x = fit.x(fit.last - (fit.last - fit.first) / 8)
    path = _path_geometry(fit.first, fit.x(fit.first), fit.last, fit.x(fit.last),
                          height * 0.5, width, height, reference)
    return LineDetection(
        True, True, "selected_branch" if multiple else "line", near_x,
        _line_offset(near_x, width, reference),
        (round(min(fit.x(fit.first), fit.x(fit.last)) - fit.width / 2), fit.first,
         round(abs(fit.x(fit.last) - fit.x(fit.first)) + fit.width), fit.last - fit.first + 1),
        int(height * 0.30), threshold,
        branch_heading_offset=(fit.x(fit.first) - near_x) / ((width - 1) / 2),
        path_line=path[0], path_target=path[1], path_heading_degrees=path[2],
        path_offset=path[3], single_track=not multiple,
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
        for x1, y1, x2, y2 in result.arms:
            cv2.line(overlay, (round(x1), y1), (round(x2), y2), (255, 175, 0), 2)
        if result.stem_line is not None:
            x1, y1, x2, y2 = result.stem_line
            cv2.line(overlay, (round(x1), y1), (round(x2), y2), (0, 255, 0), 2)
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
