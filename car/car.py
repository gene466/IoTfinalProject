from time import sleep
from math import copysign
from board import I2C
from adafruit_pca9685 import PCA9685

from adafruit_motor.motor import DCMotor
from adafruit_motor.servo import Servo

class IoTSimpleCar:
        def __init__(
                self,
                version: int,
                motor_channel: int = 1,
                servo_channel: int = 0,
                address: int = 0x60,
                pwm_frequency: float = 50.0,
        ) -> None:

                if version not in [3, 5]:
                        raise ValueError("Currently only supporting v3.0 and v5.0.")

                self._pca = PCA9685(I2C(), address=address)
                self._pca.frequency = pwm_frequency

                self._motor = None
                if motor_channel not in range(1, 5):
                        raise ValueError("Motor number should be 1/2/3/4.")
                if version == 3:
                        if motor_channel == 1:
                                self._motor_setter(9, 10, 8)
                        elif motor_channel == 2:
                                self._motor_setter(11, 12, 13)
                        elif motor_channel == 3:
                                self._motor_setter(3, 4, 2)
                        elif motor_channel == 4:
                                self._motor_setter(5, 6, 7)
                elif version == 5:
                        if motor_channel == 1:
                                self._motor_setter(11, 10)
                        elif motor_channel == 2:
                                self._motor_setter(9, 8)
                        elif motor_channel == 3:
                                self._motor_setter(15, 14)
                        elif motor_channel == 4:
                                self._motor_setter(13, 12)
                else:
                        raise ValueError("Unexpected Error: why the version is not 3 or 5?")
                self.stop_motor()

                self._servo = None
                if version == 3:
                        if servo_channel not in [0, 1, 14, 15]:
                                raise ValueError("Given you are using v3.0, I'm afraid there's no pinout for this servo ch.")
                        self._servo = Servo(self._pca.channels[servo_channel])
                elif version == 5:
                        if servo_channel not in range(8):
                                raise ValueError("Given you are using v5.0, I'm afraid there's no pinout for this servo ch.")
                        self._servo = Servo(self._pca.channels[servo_channel])
                else:
                        raise ValueError("Unexpected Error: why the version is not 3 or 5?")
                self.set_servo()

                sleep(1)
                print("IoTSimpleCar initialize done.")

        def _motor_setter(self, in1: int, in2: int, pwm = None):
                if pwm is not None:
                        self._pca.channels[pwm].duty_cycle = 0xFFFF
                self._motor = DCMotor(self._pca.channels[in1], self._pca.channels[in2])

        def __del__(self):
                self.stop_motor()
                self.set_servo()

        def set_servo(self, deg = 0, deg_range = 22):
                deg_range = abs(deg_range)
                value = max(min(deg, deg_range), -deg_range) + 90

                self._servo.angle = value
                return value

        def set_motor(self, speed = 0, speed_max = 0.25, speed_min = 0.09, speed_small = 0.01):
                if abs(speed) <= abs(speed_small):
                        # speed input is too small, consider it as 0
                        return self.stop_motor()

                direction = copysign(1.0, speed)
                abs_speed = max(min(abs(speed), abs(speed_max)), abs(speed_min))

                self._motor.throttle = direction*abs_speed
                return direction*abs_speed

        def stop_motor(self):
                self._motor.throttle = 0
                return 0

        # @property
        # def motor(self) -> DCMotor:
        #       return self._motor

        # @property
        # def servo(self) -> Servo:
        #       return self._servo

        @property
        def frequency(self) -> float:
                return self._pca.frequency

        @frequency.setter
        def frequency(self, pwm_frequency: float = 50.0) -> None:
                self._pca.frequency = pwm_frequency

if __name__ == '__main__':
        print("Starting IoTSimpleCar test. Please make sure batteries are attached and the switch is on.")

        car = IoTSimpleCar(version = 5)
        sleep(2)

        print("Front servo.")
        car.set_servo(0)
        sleep(2)
        car.set_servo(-20)
        sleep(2)
        car.set_servo(20)
        sleep(2)
        car.set_servo(0)
        print("Done.")

        print("Rear motor.")
        car.set_motor(0)
        sleep(2)
        car.set_motor(0.1)
        sleep(2)
        car.set_motor(0.2)
        sleep(2)
        car.set_motor(0)
        sleep(2)
        car.set_motor(-0.1)
        sleep(2)
        car.set_motor(-0.2)
        sleep(2)
        car.stop_motor()
        print("Done.")

