"""Control the verified M4 motor and Servo 7 steering hardware.

The channel mapping and limits match the working configuration in car.py.
"""

from math import copysign, isfinite


I2C_ADDRESS = 0x60
PWM_FREQUENCY = 50.0
MOTOR_IN1_CHANNEL = 13  # M4 on the current board
MOTOR_IN2_CHANNEL = 12
STEERING_CHANNEL = 7
STEERING_CENTER_DEGREES = 90.0
STEERING_LIMIT_DEGREES = 30.0
MAX_THROTTLE = 0.25
MIN_MOVING_THROTTLE = 0.09
THROTTLE_DEADBAND = 0.01


def _open_hardware():
    # Delay hardware imports so other parts of the application can import this
    # module on a computer without Raspberry Pi GPIO libraries.
    from board import I2C
    from adafruit_pca9685 import PCA9685
    from adafruit_motor.motor import DCMotor
    from adafruit_motor.servo import Servo

    pca = PCA9685(I2C(), address=I2C_ADDRESS)
    pca.frequency = PWM_FREQUENCY

    motor = DCMotor(
        pca.channels[MOTOR_IN1_CHANNEL],
        pca.channels[MOTOR_IN2_CHANNEL],
    )
    motor.throttle = 0

    steering = Servo(pca.channels[STEERING_CHANNEL])
    steering.angle = STEERING_CENTER_DEGREES
    return pca, motor, steering


class DriveController:
    """Drive the rear DC motor and set the front servo's target angle.

    Use as a context manager so the motor stops even if the caller fails.
    Positive and negative throttle directions still need vehicle calibration.
    """

    def __init__(self) -> None:
        self._pca, self._motor, self._steering = _open_hardware()
        self._closed = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()

    def _require_open(self) -> None:
        if self._closed:
            raise RuntimeError("DriveController is closed")

    def set_throttle(self, value: float) -> float:
        """Apply a signed throttle, using the limits from the working example.

        Returns the throttle actually sent to the motor, not physical speed.
        """
        self._require_open()
        if not isfinite(value):
            raise ValueError("throttle must be finite")
        if abs(value) <= THROTTLE_DEADBAND:
            self.stop()
            return 0.0

        magnitude = max(min(abs(value), MAX_THROTTLE), MIN_MOVING_THROTTLE)
        applied = copysign(magnitude, value)
        self._motor.throttle = applied
        return applied

    def set_steering(self, offset_degrees: float) -> float:
        """Set steering relative to center and return the servo target angle."""
        self._require_open()
        if not isfinite(offset_degrees):
            raise ValueError("steering offset must be finite")

        offset = max(min(offset_degrees, STEERING_LIMIT_DEGREES), -STEERING_LIMIT_DEGREES)
        angle = STEERING_CENTER_DEGREES + offset
        self._steering.angle = angle
        return angle

    def stop(self) -> None:
        """Stop the motor; leave the current steering angle in place."""
        self._motor.throttle = 0

    def close(self) -> None:
        """Stop the motor and center steering. Safe to call more than once."""
        if self._closed:
            return
        self._closed = True
        self.stop()
        self._steering.angle = STEERING_CENTER_DEGREES
