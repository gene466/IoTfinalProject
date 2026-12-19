"""Run one short line-following attempt from current camera frames."""

from collections import deque
from dataclasses import asdict, dataclass
from enum import Enum
import json
from pathlib import Path
from time import monotonic, monotonic_ns

from navigation.actuators.drive import STEERING_LIMIT_DEGREES
from navigation.edge import Edge, EdgeTracker

MAX_FRAME_AGE_SECONDS = 0.25
CORNER_STEERING_DEGREES = 30.0
CORNER_TIMEOUT_SECONDS = 4.0
CORNER_LINE_LOSS_SECONDS = 0.5
CORNER_MIN_TURN_SECONDS = 1.5
BRANCH_THROTTLE_LIMIT = 0.10
ALIGNMENT_DEGREES = 10.0
REJOIN_OFFSET = 0.22
REJOIN_LOSS_SECONDS = 0.30
COMMITTED_TURN_SECONDS = 1.50
COMMITTED_BLIND_SECONDS = 0.30


class ForkPhase(Enum):
    APPROACH = "approach"
    REJOIN = "rejoin"
    TURN = "turn"
    SETTLE = "settle"
    ALIGNED = "aligned"

    @property
    def low_gain(self):
        return self in (ForkPhase.SETTLE, ForkPhase.ALIGNED)


def _left_entry_offset(detection, control_offset, scale):
    """Keep a right-shifted stem from cancelling a confirmed left arm."""
    heading = detection.path_heading_degrees
    arm = detection.branch_heading_offset
    if heading is None or heading >= -ALIGNMENT_DEGREES or arm is None or arm >= 0:
        return control_offset
    # Both offsets share the same calibrated reference. Subtracting them
    # measures the turn relative to the visible stem (or near arm).
    relative = detection.path_offset - detection.offset
    if relative >= 0:
        return control_offset
    # Fade out as the arm straightens, leaving ordinary recentering intact.