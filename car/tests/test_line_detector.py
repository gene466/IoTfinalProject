"""Behavior checks for the offline detector, including unsafe views."""

import unittest

import cv2
import numpy as np

from navigation.camera.line_detector import DetectorConfig, LineDetector


class LineDetectorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.detector = LineDetector(DetectorConfig(reference_x_fraction=0.5))
        self.image = np.full((240, 320, 3), 180, dtype=np.uint8)
        self.image[:80] = 65  # A dark paper edge above the detection region.

    def test_center_and_right_have_signed_offsets(self) -> None:
        centered = self.image.copy()
        cv2.line(centered, (160, 85), (160, 239), (25, 25, 25), 3)
        result = self.detector.detect(centered)
        self.assertTrue(result.found)
        self.assertTrue(result.near_visible)
        self.assertAlmostEqual(result.offset, 0, delta=0.05)

        right = self.image.copy()
        cv2.line(right, (250, 85), (280, 239), (25, 25, 25), 3)
        result = self.detector.detect(right)
        self.assertTrue(result.found)
        self.assertGreater(result.offset, 0.5)

    def test_calibrated_camera_reference_has_signed_offsets(self) -> None:
        detector = LineDetector()
        for x, lower, upper in ((78, -0.30, -0.25),
                                (122, -0.02, 0.02),
                                (170, 0.28, 0.32)):
            image = self.image.copy()
            cv2.line(image, (x, 85), (x, 239), (25, 25, 25), 3)
            result = detector.detect(image)
            self.assertTrue(result.near_visible)
            self.assertGreater(result.offset, lower)
            self.assertLess(result.offset, upper)

    def test_line_exiting_side_is_detected_but_not_near(self) -> None:
        image = self.image.copy()
        cv2.line(image, (35, 85), (-2, 190), (25, 25, 25), 3)
        result = self.detector.detect(image)
        self.assertTrue(result.found)
        self.assertFalse(result.near_visible)
        self.assertEqual(result.reason, "line_exits_side")
        self.assertLess(result.offset, -0.8)

    def test_curved_line_can_span_a_wide_box(self) -> None:
        image = self.image.copy()
        points = np.array([(80, 108), (100, 150), (135, 195), (160, 239)],
                          dtype=np.int32)
        cv2.polylines(image, [points], False, (25, 25, 25), 4)
        result = self.detector.detect(image)
        self.assertTrue(result.found)
        self.assertTrue(result.near_visible)
        self.assertAlmostEqual(result.offset, 0, delta=0.15)

    def test_wide_black_tape_is_detected(self) -> None:
        image = np.full((240, 320, 3), 210, dtype=np.uint8)
        tape = np.array([(130, 0), (170, 0), (172, 239), (100, 239)],
                        dtype=np.int32)
        cv2.fillPoly(image, [tape], (60, 60, 60))
        result = self.detector.detect(image)
        self.assertTrue(result.found)
        self.assertTrue(result.near_visible)
        self.assertLess(result.offset, 0)

    def test_right_angle_tape_has_right_turn_hint(self) -> None:
        image = np.full((240, 320, 3), 210, dtype=np.uint8)
        cv2.rectangle(image, (165, 75), (220, 239), (60, 60, 60), -1)
        cv2.rectangle(image, (200, 75), (319, 100), (60, 60, 60), -1)
        result = self.detector.detect(image)
        self.assertEqual(result.corner_direction, 1)

    def test_far_branch_waits_until_it_reaches_the_turning_region(self) -> None:
        image = np.full((240, 320, 3), 210, dtype=np.uint8)
        cv2.rectangle(image, (150, 0), (190, 239), (60, 60, 60), -1)
        cv2.line(image, (175, 30), (319, 30), (75, 75, 75), 3)
        result = self.detector.detect(image)
        self.assertTrue(result.near_visible)
        self.assertEqual(result.corner_direction, 0)
        cv2.line(image, (175, 80), (319, 80), (75, 75, 75), 3)
        self.assertEqual(self.detector.detect(image).corner_direction, 1)

    def test_wide_straight_tape_at_edge_is_not_a_corner(self) -> None:
        image = np.full((240, 320, 3), 210, dtype=np.uint8)
        cv2.rectangle(image, (0, 0), (70, 239), (60, 60, 60), -1)
        result = self.detector.detect(image)
        self.assertEqual(result.corner_direction, 0)

        image = np.full((240, 320, 3), 210, dtype=np.uint8)
        cv2.rectangle(image, (230, 0), (319, 239), (60, 60, 60), -1)
        result = self.detector.detect(image)
        self.assertEqual(result.corner_direction, 0)

    def test_thin_floor_seam_is_not_a_corner(self) -> None:
        image = np.full((240, 320, 3), 210, dtype=np.uint8)
        cv2.rectangle(image, (150, 0), (205, 239), (60, 60, 60), -1)
        cv2.line(image, (0, 60), (319, 60), (90, 90, 90), 2)
        result = self.detector.detect(image)
        self.assertEqual(result.corner_direction, 0)

    def test_transverse_tape_is_not_a_followable_straight_line(self) -> None:
        image = np.full((240, 320, 3), 210, dtype=np.uint8)
        cv2.line(image, (0, 230), (319, 150), (60, 60, 60), 20)
        result = self.detector.detect(image)
        self.assertFalse(result.found)

    def test_blank_and_broad_dark_edge_are_rejected(self) -> None:
        blank = self.detector.detect(self.image)
        self.assertFalse(blank.found)
        self.assertFalse(self.detector.detect(self.image, branch="left").found)
        self.assertFalse(self.detector.detect(self.image, branch="right").found)
        broad = self.image.copy()
        broad[150:155] = 25
        self.assertFalse(self.detector.detect(broad).found)

    def test_two_equally_plausible_lines_are_ambiguous(self) -> None:
        image = self.image.copy()
        cv2.line(image, (80, 85), (80, 239), (25, 25, 25), 3)
        cv2.line(image, (240, 85), (240, 239), (25, 25, 25), 3)
        result = self.detector.detect(image)
        self.assertFalse(result.found)
        self.assertEqual(result.reason, "ambiguous")

    def test_y_junction_selects_requested_arm(self) -> None:
        image = np.full((240, 320, 3), 210, dtype=np.uint8)
        cv2.line(image, (145, 239), (145, 130), (45, 45, 45), 35)
        cv2.line(image, (145, 130), (0, 20), (45, 45, 45), 35)
        cv2.line(image, (145, 130), (319, 20), (45, 45, 45), 35)
        left = self.detector.detect(image, branch="left")
        right = self.detector.detect(image, branch="right")
        self.assertEqual(left.reason, "y_junction")
        self.assertTrue(left.near_visible)
        self.assertLess(left.branch_heading_offset, 0)
        self.assertEqual(right.reason, "y_junction")
        self.assertGreater(right.branch_heading_offset, 0)
        self.assertLess(left.path_heading_degrees, 0)
        self.assertGreater(right.path_heading_degrees, 0)
        self.assertLess(left.path_offset, 0)
        self.assertGreater(right.path_offset, 0)
        self.assertGreater(left.path_line[2], left.center_x)
        self.assertLess(right.path_line[2], right.center_x)

    def test_y_junction_near_top_is_detected_before_stem_reaches_fork(self) -> None:
        image = np.full((240, 320, 3), 210, dtype=np.uint8)
        cv2.line(image, (160, 239), (160, 50), (45, 45, 45), 32)
        cv2.line(image, (160, 50), (25, 0), (45, 45, 45), 20)
        cv2.line(image, (160, 50), (295, 0), (45, 45, 45), 20)
        result = self.detector.detect(image, branch="left")
        self.assertEqual(result.reason, "y_junction")
        self.assertLess(result.junction_y, 60)

    def test_straight_line_has_no_branch_heading(self) -> None:
        image = np.full((240, 320, 3), 210, dtype=np.uint8)
        cv2.line(image, (145, 239), (145, 0), (45, 45, 45), 35)
        result = self.detector.detect(image, branch="right")
        self.assertTrue(result.found)
        self.assertTrue(result.single_track)
        self.assertAlmostEqual(result.branch_heading_offset, 0, delta=0.05)

    def test_selected_branch_remains_followable_after_stem_leaves_view(self) -> None:
        image = np.full((240, 320, 3), 210, dtype=np.uint8)
        cv2.line(image, (80, 239), (300, 50), (45, 45, 45), 40)
        cv2.line(image, (0, 170), (0, 210), (45, 45, 45), 15)
        result = self.detector.detect(image, branch="right")
        self.assertEqual(result.reason, "selected_branch")
        self.assertTrue(result.near_visible)
        self.assertFalse(result.single_track)
        self.assertGreater(result.branch_heading_offset, 0.5)

    def test_left_branch_at_image_edge_keeps_left_turn_heading(self) -> None:
        image = np.full((240, 320, 3), 210, dtype=np.uint8)
        cv2.line(image, (0, 130), (140, 239), (45, 45, 45), 40)
        result = self.detector.detect(image, branch="left")
        self.assertEqual(result.reason, "line")
        self.assertTrue(result.single_track)
        self.assertLess(result.branch_heading_offset, -0.35)


if __name__ == "__main__":
    unittest.main()
