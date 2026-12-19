"""Short-lived, side-specific evidence for recovering a departing tape."""

from dataclasses import dataclass

# Seconds since the last reliable near-field observation. A partial tape
# supplies directional evidence but must never reset either deadline.
HOLD_SECONDS = 0.22
PARTIAL_SECONDS = 0.40


@dataclass(frozen=True)
class Edge:
    side: int = 0
    strength: float = 0.0
    recovery: str = ""
    offset: float = 0.0
    heading: float = 0.0
    outward_rate: float = 0.0  # image widths per second


def _side_fragment(image, threshold, side):
    """Check above the normal crop for tape that actually touches this edge."""
    import cv2

    height, width = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    mask = cv2.inRange(gray, 0, threshold)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    matches = 0
    for i in range(1, count):
        x, y, w, h, area = map(int, stats[i])
        if (h < height * 0.25 or y + h < height * 0.55
                or not 0.015 * width <= area / h <= 0.22 * width):
            continue
        touches = x == 0 if side < 0 else x + w == width
        if not touches or w > width * 0.55:
            return "conflict"
        # Require the lower end, not some unrelated far pixel, at the edge.
        column = 0 if side < 0 else width - 1
        if (labels[y + h * 3 // 4:y + h, column] == i).any():
            matches += 1
    return "fragment" if matches == 1 else ""


class EdgeTracker:
    def __init__(self):
        self.reset()

    def reset(self):
        self.last = None
        self.side = 0
        self.recovering = False
        self.confirmations = 0

    def observe(self, d, image, timestamp_ns):
        width = image.shape[1]
        if d.reason in ("y_junction", "reverse_stem", "ambiguous"):
            self.reset()
            return Edge()
        if not d.found or not d.near_visible:
            return self._missing(d, image, timestamp_ns)
        if d.center_x is None or d.offset is None:
            return Edge()

        # Measure distance from the physical sensor edges. offset saturates
        # at x=282 on the right and never reaches -1 on the left.
        x = d.center_x / (width - 1)
        side = -1 if x < 0.5 else 1
        margin = min(x, 1 - x)
        projected = margin
        outward_rate = 0.0
        previous = self.last
        if previous is not None:
            dt = (timestamp_ns - previous[0]) / 1e9
            if 0 < dt <= 0.25:
                dx = side * (x - previous[1])
                rate = dx / max(dt, 1 / 30)
                projected -= max(-0.12, min(0.12, rate * 0.12))
                outward_rate = max(0.0, rate)

        self.confirmations += 1
        if self.recovering and self.confirmations < 2:
            # A one-frame glimpse must not renew the blind travel budget.
            return Edge(side, 0.5 if margin < 0.16 else 0.0)
        self.recovering = False
        self.side = 0
        if (previous is not None and 0 < timestamp_ns - previous[0] <= 250_000_000
                and margin <= 0.16 and abs(previous[1] - x) <= 0.22
                and side * (previous[1] - 0.5) > 0):
            self.side = side
        self.last = (timestamp_ns, x, d.offset, d.path_heading_degrees or 0.0)
        strength = max(0.0, min(1.0, (0.20 - projected) / 0.15))
        return Edge(side, strength, outward_rate=outward_rate)

    def _missing(self, d, image, timestamp_ns):
        self.confirmations = 0
        if not self.side or d.reason not in ("line_exits_side", "no_candidate"):
            return Edge()
        age = (timestamp_ns - self.last[0]) / 1e9
        if not 0 < age <= PARTIAL_SECONDS:
            return Edge()
        if d.reason == "line_exits_side":
            x = d.center_x / (image.shape[1] - 1)
            if self.side * (x - 0.5) < 0.27:
                return Edge()
            mode = "partial"
        else:
            evidence = _side_fragment(image, d.threshold, self.side) if hasattr(d, "threshold") else ""
            if evidence == "conflict" or (not evidence and age > HOLD_SECONDS):
                return Edge()
            mode = evidence or "hold"
        self.recovering = True
        return Edge(self.side, 1.0, mode, self.last[2], self.last[3])
