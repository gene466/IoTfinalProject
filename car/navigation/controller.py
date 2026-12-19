"""Turn a line position into a bounded steering command."""

from math import isfinite

from navigation.actuators.drive import STEERING_LIMIT_DEGREES


# Limit both P and D together, preserving the chosen derivative time.
EXIT_KP_LIMIT = 14.0
EDGE_KP_LIMIT = 18.0


class SteeringController:
    """Bounded PID steering controller with a deadband and output smoothing."""

    def __init__(self, kp: float = 18.0, deadband: float = 0.03,
                 smoothing: float = 0.6, ki: float = 0.0,
                 kd: float = 0.0) -> None:
        if not isfinite(kp) or kp <= 0:
            raise ValueError("kp must be positive and finite")
        if not isfinite(ki) or ki < 0 or not isfinite(kd) or kd < 0:
            raise ValueError("ki and kd must be nonnegative and finite")
        if not isfinite(deadband) or not 0 <= deadband < 1:
            raise ValueError("deadband must be between 0 and 1")
        if not isfinite(smoothing) or not 0 < smoothing <= 1:
            raise ValueError("smoothing must be greater than 0 and at most 1")
        self.kp = kp
        self.ki = ki
        self.kd = kd
        self.deadband = deadband
        self.smoothing = smoothing
        self._steering = 0.0
        self._integral = 0.0
        self._previous_error: float | None = None

    def reset_error(self) -> None:
        """Start a new path without a derivative spike or old integral bias."""
        self._integral = 0.0
        self._previous_error = None

    def update(self, line_offset: float, dt: float = 1 / 15, *,
               unwind: bool = False, tracking: bool = False, edge: float = 0.0) -> float:
        """Positive image offset steers right; negative steers left."""
        if not isfinite(line_offset) or not -1 <= line_offset <= 1:
            raise ValueError("line_offset must be finite and between -1 and 1")
        if not isfinite(dt) or dt <= 0:
            raise ValueError("dt must be positive and finite")
        error = 0.0 if abs(line_offset) < self.deadband else line_offset
        derivative = (0.0 if self._previous_error is None
                      else (error - self._previous_error) / dt)
        proposed_integral = self._integral + error * dt
        limit = EXIT_KP_LIMIT + (EDGE_KP_LIMIT - EXIT_KP_LIMIT) * edge
        scale = min(1.0, limit / self.kp) if tracking else 1.0
        target = (scale * (self.kp * error + self.kd * derivative)
                  + self.ki * proposed_integral)
        if abs(target) <= STEERING_LIMIT_DEGREES or target * error < 0:
            self._integral = proposed_integral
        else:
            target -= self.ki * error * dt
        self._previous_error = error
        target = max(-STEERING_LIMIT_DEGREES, min(STEERING_LIMIT_DEGREES, target))
        # Release the old turn quickly, but smooth new steering as usual.
        gain = self.smoothing
        if unwind and self._steering * (target - self._steering) < 0:
            gain = max(gain, 0.9)
            if target * self._steering < 0:
                self._steering *= 1 - gain
                self._steering += self.smoothing * target
                return self._steering
        self._steering += gain * (target - self._steering)
        return self._steering
