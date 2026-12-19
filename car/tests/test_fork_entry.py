"""Exercise fork detection and steering together at the calibrated camera offset."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from navigation import navigator
from navigation.camera.line_detector import LineDetector
from navigation.controller import SteeringController
from navigation.reverse import ReverseDetector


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
        self.assertEqual(samples[8]["detection"].reason, "y_junction")
        self.assertEqual(samples[9]["detection"].reason, "selected_branch")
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

    def test_disconnected_parallel_marks_are_not_a_fork(self):
        image = np.full((240, 320, 3), 225, np.uint8)
        image[20:30, 60:85] = 20
        image[20:30, 160:185] = 20
        image[80:, 110:135] = 20
        for side in ("left", "right"):
            result = LineDetector().detect(image, branch=side)
            self.assertEqual(result.reason, "line")
            self.assertTrue(np.isfinite(result.path_offset))


def close_fork():
    # Outline reconstructed from the 320x240 equivalent of the panel mask.
    # The left arm is clipped, and the common stem is outside the field.
    image = np.full((240, 320, 3), 215, np.uint8)
    outline = np.array([(0, 102), (110, 212), (119, 214), (126, 211), (287, 0),
                        (319, 0), (319, 7), (178, 239), (69, 239), (0, 152)])
    cv2.fillPoly(image, [outline], (30, 30, 30))
    return image


class CloseForkTests(unittest.TestCase):
    def test_v_at_bottom_with_no_stem(self):
        detector = LineDetector()
        reverse = ReverseDetector()
        for frame in (close_fork(), cv2.flip(close_fork(), 1)):
            for branch, side in (("left", -1), ("right", 1)):
                d = detector.detect(frame, branch)
                self.assertEqual(d.reason, "y_junction")
                self.assertGreater(d.junction_y, 200)
                self.assertEqual(len(d.arms), 2)
                self.assertIsNone(d.stem_line)
                self.assertGreater(d.path_heading_degrees * side, 20)
                self.assertGreater(d.path_offset * side, 0)
                self.assertEqual(reverse.detect(frame, branch).reason, "y_junction")

    def test_translated_and_blurred_forks(self):
        detector = LineDetector()
        for frame in (close_fork(), cv2.flip(close_fork(), 1)):
            for dx in (-24, -12, 0, 12, 24):
                for dy in (-24, -12, 0, 6, 12, 18):
                    transform = np.float32([[1, 0, dx], [0, 1, dy]])
                    image = cv2.warpAffine(frame, transform, (320, 240),
                                           borderMode=cv2.BORDER_REPLICATE)
                    for test in (image, cv2.GaussianBlur(image, (9, 9), 0)):
                        for branch, side in (("left", -1), ("right", 1)):
                            result = detector.detect(test, branch)
                            self.assertEqual(result.reason, "y_junction")
                            self.assertGreater(result.path_heading_degrees * side, 0)

    def test_fork_stays_observable_after_three_single_line_frames(self):
        straight = np.full_like(close_fork(), 215)
        straight[:, 110:135] = 30
        for branch, side in (("left", -1), ("right", 1)):
            images = iter([fork_frame(90)] + [straight] * 4 +
                          [close_fork(), np.full_like(straight, 215)])
            samples = []
            def capture():
                return SimpleNamespace(image=next(images), received_at_ns=navigator.monotonic_ns(),
                                       frame_id=len(samples))
            result = navigator.follow_line(
                SimpleNamespace(capture_frame=capture), LineDetector(), SteeringController(kp=30),
                5, 0.15, branch=branch, report=lambda _: None,
                panel=SimpleNamespace(submit=lambda _, s: samples.append(s)))
            self.assertEqual(result.frames, 7)
            self.assertEqual(samples[5]["detection"].reason, "y_junction")
            self.assertGreater(samples[5]["steering_degrees"] * side, 0)
            self.assertIsNone(samples[6]["steering_degrees"])
