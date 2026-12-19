"""Measure tape geometry, including outgoing arms and the optional stem of a fork.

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
    merge_y: float | None = None


class LineDetector:
    """Detect a narrow dark line, including one that exits a frame side."""

    def __init__(self, config: DetectorConfig | None = None) -> None:
        self.config = config or DetectorConfig()

    def detect(self, image_rgb: np.ndarray, branch: str | None = None,
               *, previous_path=None, rejoin=False) -> LineDetection:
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
            if branch not in ("left", "center", "right", "stem"):
                raise ValueError("branch must be left, center, right or stem")
            full_mask = gray_full <= threshold
            rows = _tape_rows(full_mask)
            reference = self.config.reference_x_fraction
            fork = None
            if previous_path is None or previous_path.reason == "y_junction":
                fork = _fork(rows, full_mask, threshold, branch, reference,
                             self.config.allow_distant_fork, rejoin=rejoin)
            same_fork = (fork is not None and previous_path is not None
                         and fork.junction_y >= previous_path.junction_y - height * 0.24
                         and (len(previous_path.arms) != 3 or len(fork.arms) == 3))
            if fork is not None and (previous_path is None or same_fork):
                return fork
            if previous_path is not None:
                tracked, uncertain = _track_arm(
                    rows, width, height, threshold, reference, previous_path)
                if tracked is not None:
                    return tracked
                if uncertain:
                    return LineDetection(False, False, "branch_uncertain", None, None,
                                         None, roi_top_y, threshold)
                if (previous_path.reason != "y_junction" or len(previous_path.arms) == 3
                        or fork is not None):
                    return LineDetection(False, False, "selected_branch_lost", None, None,
                                         None, roi_top_y, threshold)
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


def _fork(rows, full_mask, threshold, branch, reference, allow_distant, *, rejoin=False):
    """Find two or three converging arms and their common merge."""
    width = full_mask.shape[1]
    splits = [(y, runs) for y, runs in rows.items() if 2 <= len(runs) <= 3
              and all(b[0] - a[1] >= width * 0.01 for a, b in zip(runs, runs[1:]))]
    if not splits:
        return None
    fork = _regular_fork(rows, splits, full_mask, threshold, branch, reference, allow_distant)
    if fork is not None and len(fork.arms) == 3:
        return fork
    return _close_trident(rows, splits, full_mask, threshold, branch, reference, rejoin=rejoin) or fork


def _regular_fork(rows, splits, full_mask, threshold, branch, reference, allow_distant):
    height, width = full_mask.shape
    split, last_runs = splits[-1]
    gap_x = (last_runs[0][1] + last_runs[-1][0]) / 2
    merged = [_sample(y, runs[0]) for y, runs in rows.items()
              if y > split and len(runs) == 1 and runs[0][1] - runs[0][0] < width * 0.60]
    if (not merged or merged[0][0] - split > height * 0.06
            or abs(merged[0][1] - gap_x) > merged[0][2] / 2
            or merged[-1][0] < height * (0.45 if allow_distant else 0.93)):
        return None
    near_visible = merged[-1][0] >= height * 0.93
    # A coincident dark patch below two unrelated marks is not a merge.
    # Only look below the last gap so an upper crossbar cannot connect them.
    arms = _fork_arms(splits, full_mask, merged[-1], 3)
    if not arms and len(last_runs) == 2:
        arms = _fork_arms(splits, full_mask, merged[-1], 2)
    if not arms:
        return None
    left, right = arms[0], arms[-1]
    convergence = left.slope - right.slope
    if convergence <= 0.15:
        return None
    cross_y = (right.intercept - left.intercept) / convergence
    bottom = height if near_visible else merged[-1][0]
    if not split - 2 <= cross_y <= bottom + (left.width + right.width) / convergence:
        return None
    if len(arms) == 3 and abs(arms[1].x(cross_y) - left.x(cross_y)) > (
            width * 0.025 + max(a.width for a in arms)):
        return None
    return _fork_detection(arms, merged, split, cross_y, width, height, threshold, branch, reference)


def _close_trident(rows, splits, mask, threshold, branch, reference, *, rejoin=False):
    """Recognize a broad, clipped merge that reaches the bottom of the image."""
    height, width = mask.shape
    triples = [(y, runs) for y, runs in splits if len(runs) == 3]
    if len(triples) < 5:
        return None
    split = triples[-1][0]
    # Near the camera the three gaps can close at different heights. Keep
    # the broad joined stripe and check that it actually connects the arms.
    merged = [_sample(y, runs[0]) for y, runs in rows.items()
              if y > split and len(runs) == 1]
    if not merged or merged[-1][0] < height * 0.93 or merged[0][0] - split > height * 0.38:
        return None
    arms = _fork_arms(triples, mask, merged[-1], 3, allow_clipped=True)
    if not arms:
        return None
    left, middle, right = arms
    if left.slope - middle.slope <= 0.10 or middle.slope - right.slope <= 0.10:
        return None
    spread = left.slope - right.slope
    cross_y = (right.intercept - left.intercept) / spread
    if not split - 2 <= cross_y <= height + (left.width + right.width) / spread:
        return None
    if abs(middle.x(cross_y) - left.x(cross_y)) > width * 0.025 + max(a.width for a in arms):
        return None
    near_y, near_x, near_width = merged[-1]
    # The projected arms must reach the same near stripe. Connectivity alone
    # could mistake a wide transverse mark for a junction.
    if any(abs(arm.x(near_y) - near_x) > (near_width + arm.width) / 2 for arm in arms):
        # A clipped trident can meet well above the bottom. Require a
        # measured stem and check all three arms at the actual intersection.
        if not rejoin or not any(r[0][0] == 0 or r[-1][1] == width for _, r in triples):
            return None
        stem = _fit_stem(merged, cross_y, width, height)
        if (stem is None and branch == "center" and height * 0.60 <= cross_y < height
                and abs(middle.x(cross_y) - left.x(cross_y)) <= width * 0.06):
            # As the merge approaches, less than 25% of the stem remains.
            # Require a tight three-way intersection inside the joined tape.
            y, x, span = min(merged, key=lambda row: abs(row[0] - cross_y))
            if (abs(y - cross_y) <= height * 0.03
                    and all(abs(arm.x(y) - x) <= span / 2 for arm in arms)):
                stem = _fit_stem(merged, cross_y, width, height, min_fraction=0.12)
        if (stem is None or stem.first - cross_y > height * 0.15
                or any(abs(arm.x(cross_y) - stem.x(cross_y)) > (arm.width + stem.width) / 2
                       for arm in arms)):
            return None
    junction_y = merged[0][0]
    return _fork_detection(arms, merged, junction_y, cross_y, width, height, threshold,
                           branch, reference)


def _fit_stem(merged, cross_y, width, height, *, min_fraction=0.25):
    stem_rows = [row for row in merged if row[0] >= cross_y and row[2] < width * 0.32]
    stem = _fit_tape(stem_rows, width, height * min_fraction)
    if stem is not None and stem.last < height * 0.94:
        stem = None
    return stem


def _fork_detection(arms, merged, split, cross_y, width, height, threshold, branch, reference):
    left, right = arms[0], arms[-1]
    near_visible = merged[-1][0] >= height * 0.93
    bottom = height if near_visible else merged[-1][0]

    # Below the join, only a long, distinct common stripe can establish
    # vehicle alignment. A broad V at the bottom is valid for choosing an arm.
    stem = _fit_stem(merged, cross_y, width, height)
    near_x = float(np.median([row[1] for row in merged[-5:]]))
    near_width = stem.width if stem else merged[-1][2]
    if branch == "stem":
        # A close V has a merge but no measurable stem heading yet.
        chosen = stem
        target_y = height * 0.5
    else:
        chosen = {"left": left, "right": right,
                  "center": arms[1] if len(arms) == 3 else None}[branch]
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
        arms=tuple(arm.segment for arm in arms), stem_line=stem.segment if stem else None,
        junction_offset=_line_offset(left.x(cross_y), width, reference),
        merge_y=min(height, cross_y),
    )


def _fork_arms(splits, mask, stem_sample, count, allow_clipped=False):
    height, width = mask.shape
    samples = [(y, runs) for y, runs in splits if len(runs) == count]
    if len(samples) < 5:
        return ()
    row, runs = samples[-1]
    _, labels = cv2.connectedComponents(mask[row:].astype(np.uint8))
    stem_y, stem_x, _ = stem_sample
    join = labels[stem_y - row, round(stem_x)]
    if not join or any(labels[0, (a + b - 1) // 2] != join for a, b in runs):
        return ()
    fits = [_fit_fork_arm([(y, runs[i]) for y, runs in samples], width, height * 0.035,
                          allow_clipped) for i in range(count)]
    return tuple(fits) if all(fits) else ()


def _fit_fork_arm(rows, width, min_span, allow_clipped):
    interior = [_sample(y, run) for y, run in rows if 0 < run[0] and run[1] < width]
    fit = _fit_tape(interior, width, min_span)
    if fit is not None or not allow_clipped:
        return fit
    clipped_left = any(a == 0 for _, (a, _) in rows)
    clipped_right = any(b == width for _, (_, b) in rows)
    if clipped_left == clipped_right:
        return None
    # Fit the visible inside edge when the other edge is outside the frame.
    # The widest observed row provides a lower bound on the prong width.
    prong_width = (float(np.median([w for _, _, w in interior])) if interior
                   else max(b - a for _, (a, b) in rows))
    points = [(y, b - 0.5 - prong_width / 2 if clipped_left else a - 0.5 + prong_width / 2,
               prong_width) for y, (a, b) in rows]
    return _fit_tape(points, width, min_span)


def _track_arm(rows, width, height, threshold, reference, previous):
    """Rank visible stripes by continuity at two image rows and by heading."""
    top_x, _, bottom_x, bottom_y = previous.path_line
    slope = (bottom_x - top_x) / bottom_y
    lower_rows = [(y, runs) for y, runs in reversed(rows.items()) if y >= height * 0.30]
    if not lower_rows:
        return None, False
    candidates = []
    multiple = any(len(runs) > 1 for _, runs in lower_rows)
    near_y, roots = lower_rows[0]
    for root in roots if near_y >= height * 0.90 else ():
        points = [_sample(near_y, root)]
        if points[0][2] > width * 0.32:
            continue
        for y, runs in lower_rows[1:]:
            last_y, last_x, last_width = points[-1]
            if last_y - y > height * 0.05:
                break
            next_points = [_sample(y, run) for run in runs]
            overlapping = [p for p in next_points
                           if p[2] <= width * 0.32 and
                           abs(p[1] - last_x) <= (last_width + p[2]) / 2 + 2]
            if overlapping:
                anchor_y, anchor_x, _ = points[max(0, len(points) - 6)]
                direction = slope if anchor_y == last_y else (last_x - anchor_x) / (last_y - anchor_y)
                projected = last_x + direction * (y - last_y)
                points.append(min(overlapping, key=lambda p: abs(p[1] - projected)))
        fit = None
        for length in (len(points), len(points) * 2 // 3):
            fit = _fit_tape(list(reversed(points[:length])), width, height * 0.22)
            if fit is not None:
                break
        if fit is None:
            continue
        near = fit.last - (fit.last - fit.first) * 0.15
        far = fit.first + (fit.last - fit.first) * 0.25
        near_error = abs(fit.x(near) - (top_x + slope * near)) / width
        far_error = abs(fit.x(far) - (top_x + slope * far)) / width
        angle_error = abs(degrees(atan(slope) - atan(fit.slope)))
        score = 0.55 * near_error + 0.45 * far_error + 0.0015 * angle_error
        normal_motion = near_error <= 0.25 and far_error <= 0.30 and score <= 0.26
        if not multiple and angle_error <= 20:
            normal_motion |= (near_error <= 0.28 and far_error <= 0.28
                              and abs(fit.x(near) - reference * (width - 1)) < width * 0.12)
        # A sharp yaw can swing the preview point far faster than the near
        # tape. Allow that pivot when the near stripe still moves continuously.
        turning = (not multiple and abs(slope) > 0.50 and near_error <= 0.34
                   and angle_error <= 52
                   and abs(fit.x(near) - reference * (width - 1)) <= width * 0.22)
        if normal_motion or turning:
            candidates.append((score, fit, length < len(points)))
    candidates.sort(key=lambda candidate: candidate[0])
    if not candidates:
        # Fragments near the projected stripe can justify a longer search,
        # but cannot reset the time since the last complete observation.
        support = sum(any(abs(_sample(y, run)[1] - (top_x + slope * y)) < width * 0.08
                          and run[1] - run[0] < width * 0.20 for run in runs)
                      for y, runs in lower_rows if y >= height * 0.55)
        return None, support >= max(5, height * 0.05)
    if len(candidates) > 1 and candidates[1][0] - candidates[0][0] < 0.035:
        return None, True
    _, fit, shortened = candidates[0]
    return _arm_detection(fit, width, height, threshold, reference, multiple or shortened), False


def _separate_arm(rows, width, height, threshold, branch, reference):
    """After the join leaves the frame, select a visible, continuous stripe."""
    points = []
    multiple = False
    for y, runs in rows.items():
        if y < height * 0.30:
            continue
        multiple |= len(runs) > 1
        if branch == "center" and len(runs) == 2:
            continue
        index = len(runs) // 2 if branch == "center" else (0 if branch == "left" else -1)
        point = _sample(y, runs[index])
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
    return _arm_detection(fit, width, height, threshold, reference, multiple)


def _arm_detection(fit, width, height, threshold, reference, multiple):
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
