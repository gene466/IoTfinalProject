"""Exercise fork detection and steering together at the calibrated camera offset."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from navigation import navigator
from navigation.camera.line_detector import LineDetector
from navigation.controller import SteeringController


def fork_frame(y):
    image = np.full((240, 320, 3), 225, np.uint8)
    cv2.line(image, (160, 300), (160, y), (20, 20, 20), 25)
    for slope in (-0.65, 1.0):
        cv2.line(image, (160, y), (int(160 + slope * y), 0), (20, 20, 20), 25)
    return image


def replay(branch, scale):
    samples = []
    images = [fork_frame(y) for y in (0, 50, 80, 110, 140, 170, 200, 230, 250, 270)]
    images.append(np.full_like(images[0], 225))

    def timestamp():
        return round(len(samples) * 1e9 / 15)

    def capture():
        return SimpleNamespace(image=images[len(samples)], received_at_ns=timestamp(),
                               frame_id=len(samples))

    with patch.object(navigator, "monotonic_ns", timestamp):
        navigator.follow_line(
            SimpleNamespace(capture_frame=capture), LineDetector(),
            SteeringController(kp=30, kd=0.6), 5, 0.15, branch=branch,
            left_turn_scale=scale, report=lambda _: None,
            panel=SimpleNamespace(submit=lambda _, sample: samples.append(sample)))
    return samples


class ForkEntryTests(unittest.TestCase):
    def test_left_arm_wins_over_right_shifted_stem(self):
        samples = replay("left", 1.15)
        first = samples[1]
        self.assertEqual(first["detection"].reason, "y_junction")
        self.assertGreater(first["detection"].path_offset, 0)
        self.assertLess(first["virtual_line_offset"], -0.2)
        self.assertLess(first["steering_degrees"], -5)
        self.assertLess(samples[4]["steering_degrees"], -15)
        self.assertEqual(samples[8]["detection"].reason, "selected_branch")
        self.assertLess(samples[8]["steering_degrees"], -8)
        self.assertIsNone(samples[-1]["steering_degrees"])

    def test_scale_only_affects_left_entry(self):
        def angles(branch, scale):
            return [s["steering_degrees"] for s in replay(branch, scale)]
        self.assertEqual(angles("right", 0.8), angles("right", 1.5))
        low, high = angles("left", 0.8), angles("left", 1.5)
        self.assertEqual(low[0], high[0])
        self.assertLess(high[4], low[4])
        self.assertTrue(all(abs(a) <= 30 for a in high[:-1]))

    def test_minimum_five_split_rows_have_distinct_endpoints(self):
        image = np.full((240, 320, 3), 225, np.uint8)
        image[20:30, 60:85] = 20
        image[20:30, 160:185] = 20
        image[80:, 110:135] = 20
        for side in ("left", "right"):
            result = LineDetector().detect(image, branch=side)
            self.assertEqual(result.reason, "y_junction")
            self.assertTrue(np.isfinite(result.path_offset))
