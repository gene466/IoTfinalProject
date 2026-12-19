"""Closed-loop regression with synthetic measurements, not calibrated vehicle data."""

from collections import deque
from math import atan, degrees, radians, sin, tan
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from navigation import navigator
from navigation.controller import SteeringController


class DelayedCar:
    """Straight road after a fork, delayed steering and a lateral disturbance."""

    def __init__(self, side, delay, speed, disturbance=0.03, steps=1):
        self.disturbance = disturbance
        self.steps = steps
        self.side = side
        self.speed = speed
        self.frame = 0
        self.delay = deque([0.0] * delay)
        self.yaw = self.x = 0.0
        self.samples = []
        self.stopped = False

    def clock(self):
        return self.frame / 15

    def clock_ns(self):
        return round(self.clock() * 1e9)

    def capture_frame(self):
        self.frame += 1
        return SimpleNamespace(frame_id=self.frame, received_at_ns=self.clock_ns(),
                               image=SimpleNamespace(shape=(240, 320, 3)))

    def detect(self, image, branch=None):
        # Project near and far points on a straight line, in metres.
        near = -(self.x + 0.30 * tan(self.yaw)) / 0.18
        far = -(self.x + 0.52 * tan(self.yaw)) / 0.18
        reason = "selected_branch" if branch else "line"
        if self.frame == 1:
            far = 0.36 * self.side
            reason = "y_junction"
        center = 122 + 159.5 * near
        if not 0 <= center < 320:
            reason = "no_candidate"
        self.samples.append((near, reason))
        return SimpleNamespace(
            reason=reason, found=0 <= center < 320, near_visible=0 <= center < 320,
            offset=max(-1, min(1, near)), center_x=center, path_offset=max(-1, min(1, far)),
            single_track=True, junction_y=150, corner_direction=0,
            branch_heading_offset=far - near,
            path_heading_degrees=degrees(atan((far - near) * 1.6)),
        )

    def command(self, throttle, steering):
        self.delay.append(steering)
        distance = self.speed * (throttle / 0.15) / 15
        self.yaw += distance / 0.16 * tan(radians(self.delay.popleft()))
        self.x += distance * sin(self.yaw)
        if 6 <= self.frame < 6 + self.steps:
            self.x += self.disturbance * self.side / self.steps

    def stop(self):
        self.stopped = True


class ExitStabilityTests(unittest.TestCase):
    def test_delayed_steering_converges_after_both_turns(self):
        for branch, side in (("left", -1), ("right", 1)):
            for delay in range(1, 5):
                for speed in (0.45, 0.65, 0.85, 1.0):
                    car = DelayedCar(side, delay, speed)
                    with self.subTest(branch=branch, delay=delay, speed=speed), \
                            patch.object(navigator, "monotonic", car.clock), \
                            patch.object(navigator, "monotonic_ns", car.clock_ns):
                        result = navigator.follow_line(
                            car, car, SteeringController(kp=30, kd=0.6), 5, 0.15,
                            drive=car, report=lambda _: None, branch=branch)
                        self.assertEqual(result.reason, "duration_complete")
                        self.assertTrue(car.stopped)
                        self.assertEqual(car.samples[-1][1], "line")
                        self.assertLess(max(abs(e) for e, _ in car.samples[-15:]), 0.06)


    def test_sustained_lateral_disturbance_recovers_without_leaving_the_track(self):
        # Force a drift over five frames, including true camera dropouts.
        lost_sight = 0
        for branch, side in (("left", -1), ("right", 1)):
            for delay in range(1, 5):
                for speed in (0.45, 0.65, 0.85, 1.0):
                    car = DelayedCar(side, delay, speed, disturbance=0.14, steps=5)
                    with self.subTest(branch=branch, delay=delay, speed=speed), \
                            patch.object(navigator, "monotonic", car.clock), \
                            patch.object(navigator, "monotonic_ns", car.clock_ns):
                        result = navigator.follow_line(
                            car, car, SteeringController(kp=30, kd=0.6), 6, 0.15,
                            drive=car, report=lambda _: None, branch=branch)
                        lost_sight += any(reason == "no_candidate" for _, reason in car.samples)
                        self.assertEqual(result.reason, "duration_complete")
                        self.assertTrue(car.stopped)
                        self.assertLess(max(abs(e) for e, _ in car.samples[-15:]), 0.10)
        self.assertGreater(lost_sight, 0)
