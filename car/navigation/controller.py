"""Turn a line position into a bounded steering command."""

from math import isfinite

from navigation.actuators.drive import STEERING_LIMIT_DEGREES


class SteeringController:
    """Small proportional controller with a deadband and output smoothing."""

    def __init__(self, kp: float = 18.0, deadband: float = 0.03,
                 smoothing: float = 0.6) -> None:
        if not isfinite(kp) or kp <= 0:
            raise ValueError("kp must be positive and finite")
        if not isfinite(deadband) or not 0 <= deadband < 1:
            raise ValueError("deadband must be between 0 and 1")
        if not isfinite(smoothing) or not 0 < smoothing <= 1:
            raise ValueError("smoothing must be greater than 0 and at most 1")
        self.kp = kp
        self.deadband = deadband
        self.smoothing = smoothing
        self._steering = 0.0

    def update(self, line_offset: float) -> float:
        """Positive image offset steers right; negative steers left."""
        if not isfinite(line_offset) or not -1 <= line_offset <= 1:
            raise ValueError("line_offset must be finite and between -1 and 1")
        target = 0.0 if abs(line_offset) < self.deadband else self.kp * line_offset
        target = max(-STEERING_LIMIT_DEGREES, min(STEERING_LIMIT_DEGREES, target))
        self._steering += self.smoothing * (target - self._steering)
        return self._steering
