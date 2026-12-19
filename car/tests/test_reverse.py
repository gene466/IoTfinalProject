"""Offline reverse driving with synthetic frames and a deterministic clock."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from navigation.controller import SteeringController
from navigation.camera.line_detector import LineDetector
from navigation.navigator import RouteStep, follow_line
from navigation.reverse import ReturnPath, ReverseDetector, load_route, reverse_to_y


def tape(y=0, center=122, end=122):
    image = np.full((240, 320, 3), 225, np.uint8)
    cv2.line(image, (center, 239), (end, y), (20, 20, 20), 24)
    return image


def fork(y=135, center=122, end=122):
    image = tape(y, center, end)
    for sign in (-1, 1):
        cv2.line(image, (end, y), (end + sign * int(y * 0.65), 0), (20, 20, 20), 24)
    return image


def route(side=1, throttle=0.10):
    return ReturnPath([RouteStep(i * 100_000_000, side * (20 - i), 0.10,
                            i < 3, 0.0, 0.0) for i in range(10)], throttle)


class Run:
    def __init__(self, images, age=0):
        self.images = iter(images)
        self.age = age
        self.frame = 0
        self.commands = []
        self.samples = []
        self.stopped = False

    def capture_frame(self):
        self.frame += 1
        return SimpleNamespace(frame_id=self.frame, image=next(self.images), height=240,
                               received_at_ns=self.frame * 100_000_000 - int(self.age * 1e9))

    def command(self, throttle, steering):
        self.commands.append((throttle, steering))
        self.stopped = False

    def stop(self):
        self.stopped = True

    def submit(self, timestamp, sample):
        self.samples.append(sample)

    def run(self, branch="right", duration=5, throttle=0.10):
        with patch("navigation.reverse.monotonic", lambda: self.frame / 10), \
                patch("navigation.reverse.monotonic_ns", lambda: self.frame * 100_000_000):
            return reverse_to_y(self, ReverseDetector(), route(1 if branch == "right" else -1, throttle),
                                branch, duration, drive=self, panel=self,
                                report=lambda _: None)


class EdgeRecoveryTests(unittest.TestCase):
    @staticmethod
    def approach(side):
        positions = [80, 42, 18] if side < 0 else [180, 240, 286, 305]
        return [tape(center=x, end=x) for x in positions]

    @staticmethod
    def fragment(side, y):
        image = np.full_like(tape(), 225)
        cv2.line(image, (160 + side * 83, 0), (160 + side * 165, y), (20, 20, 20), 16)
        return image

    def forward(self, side, missing):
        branch = "left" if side < 0 else "right"
        approach = self.approach(side)
        car = Run([fork()] + [tape()] * 4 + approach + missing
                  + approach[::-1] + [tape(), tape(180)])
        steps = []
        with patch("navigation.navigator.monotonic", lambda: car.frame / 10), \
                patch("navigation.navigator.monotonic_ns", lambda: car.frame * 100_000_000):
            result = follow_line(car, LineDetector(), SteeringController(kp=30, kd=0.6),
                                 5, 0.15, drive=car, branch=branch, route=steps, panel=car,
                                 report=lambda _: None)
        self.assertTrue(car.stopped)
        return result, car, steps

    def test_both_edges_full_frame_recovery_then_reverse(self):
        for side in (-1, 1):
            branch = "left" if side < 0 else "right"
            missing = [self.fragment(side, y) for y in (205, 180, 160)]
            result, car, steps = self.forward(side, missing)
            self.assertEqual(result.reason, "short_line")
            held = [s for s in car.samples if s.get("edge_recovery")]
            self.assertEqual([s["edge_recovery"] for s in held],
                             ["partial", "partial", "fragment"])
            for s in held:
                self.assertGreater(s["steering_degrees"] * side, 0)
                self.assertLessEqual(s["commanded_throttle"], 0.10)
            reverse = Run(self.approach(side) + [np.full_like(tape(), 225)] * 2
                          + self.approach(side)[::-1] + [fork()] * 3)
            with patch("navigation.reverse.monotonic", lambda: reverse.frame / 10), \
                    patch("navigation.reverse.monotonic_ns", lambda: reverse.frame * 100_000_000):
                back = reverse_to_y(reverse, ReverseDetector(), ReturnPath(steps, 0.1),
                                    branch, 5, drive=reverse, panel=reverse, report=lambda _: None)
            self.assertEqual(back.reason, "returned_to_y")
            self.assertEqual(sum(s["reverse_phase"] == "edge_replay"
                                 for s in reverse.samples), 2)
            self.assertTrue(reverse.stopped)

    def test_blank_and_fragment_have_separate_limits(self):
        blank = np.full_like(tape(), 225)
        for side in (-1, 1):
            self.assertEqual(self.forward(side, [blank] * 2)[0].reason, "short_line")
            for image, limit in ((blank, 2), (self.fragment(side, 160), 4)):
                result, car, steps = self.forward(side, [image] * 6)
                self.assertEqual(result.reason, "edge_lost")
                self.assertEqual(sum(bool(s.get("edge_recovery")) for s in car.samples), limit)
                self.assertEqual(len(steps), len(car.commands))
            car = Run(self.approach(side) + [blank] * 5)
            self.assertEqual(car.run("left" if side < 0 else "right").reason, "edge_lost")
            self.assertTrue(car.stopped)

    def test_opposite_edge_does_not_extend_recovery(self):
        for side in (-1, 1):
            result, car, _ = self.forward(side, [self.fragment(-side, 205)])
            self.assertEqual(result.reason, "line_exits_side")
            self.assertFalse(car.samples[-1].get("edge_recovery"))
            result, _, _ = self.forward(side, [self.fragment(-side, 160)])
            self.assertEqual(result.reason, "no_candidate")


class ReverseTests(unittest.TestCase):
    def test_stops_at_wide_clipped_tridents_from_both_runs(self):
        # Outlines traced from the two panel masks, including the prong
        # entering from the left and the broad junction near the bottom.
        outlines = (
            [(26, 0), (85, 0), (268, 239), (259, 0), (302, 0), (350, 258),
             (384, 325), (280, 325), (264, 306), (254, 311), (0, 211), (0, 164), (203, 244)],
            [(59, 0), (106, 0), (267, 226), (299, 0), (349, 0), (349, 170),
             (361, 325), (186, 325), (0, 220), (0, 165), (195, 265), (201, 257)],
        )
        detector = ReverseDetector()
        transform = cv2.getRotationMatrix2D((160, 120), 5, 1)
        for outline in outlines:
            image = np.full_like(tape(), 225)
            polygon = np.rint(np.asarray(outline) * (319 / 434, 239 / 325)).astype(np.int32)
            cv2.fillPoly(image, [polygon], (25, 25, 25))
            rotated = cv2.warpAffine(image, transform, (320, 240), borderMode=cv2.BORDER_REPLICATE)
            thick = cv2.erode(image, np.ones((5, 5), np.uint8))
            for frame in (image, rotated, cv2.GaussianBlur(thick, (9, 9), 0), cv2.flip(image, 1)):
                fits = [detector.detect(frame, branch) for branch in ("left", "center", "right")]
                for fit in fits:
                    self.assertEqual(fit.reason, "y_junction")
                    self.assertEqual(len(fit.arms), 3)
                self.assertLess(fits[0].path_heading_degrees, fits[1].path_heading_degrees)
                self.assertLess(fits[1].path_heading_degrees, fits[2].path_heading_degrees)
                car = Run([tape(), tape(), frame])
                self.assertEqual(car.run().reason, "returned_to_y")
                self.assertEqual(len(car.commands), 2)
                self.assertTrue(car.stopped)

    def test_parallel_tracks_joined_by_a_transverse_bar_are_not_a_trident(self):
        image = np.full_like(tape(), 225)
        for x in (25, 120, 215):
            cv2.line(image, (x, 0), (x, 239), (20, 20, 20), 25)
        cv2.rectangle(image, (12, 180), (228, 239), (20, 20, 20), -1)
        self.assertNotEqual(ReverseDetector().detect(image, "right").reason, "y_junction")

    def test_round_trip_keeps_visible_endpoint_and_retraces_recorded_commands(self):
        for branch in ("left", "right"):
            blank = np.full_like(tape(), 225)
            car = Run([fork()] + [tape()] * 4 + [tape(180), blank, tape(), fork(210)]
                      + [fork()] * 3)
            steps = []
            with patch("navigation.navigator.monotonic", lambda: car.frame / 10), \
                    patch("navigation.navigator.monotonic_ns", lambda: car.frame * 100_000_000):
                out = follow_line(car, LineDetector(), SteeringController(kp=30, kd=0.6),
                                  5, 0.15, drive=car, branch=branch, route=steps,
                                  report=lambda _: None)
            self.assertEqual(out.reason, "short_line")
            self.assertTrue(car.stopped)
            self.assertEqual(len(steps), len(car.commands))
            with patch("navigation.reverse.monotonic", lambda: car.frame / 10), \
                    patch("navigation.reverse.monotonic_ns", lambda: car.frame * 100_000_000):
                back = reverse_to_y(car, ReverseDetector(), ReturnPath(steps, 0.1),
                                    branch, 5, drive=car, report=lambda _: None)
            self.assertEqual(back.reason, "returned_to_y")
            self.assertTrue(car.stopped)
            self.assertTrue(all(t < 0 for t, _ in car.commands[len(steps):]))

    def test_replay_both_branches_and_stop_on_first_visible_fork(self):
        for branch, sign in (("left", -1), ("right", 1)):
            run = Run([tape(220), tape(), fork(210)] + [fork()] * 3)
            result = run.run(branch)
            self.assertEqual(result.reason, "returned_to_y")
            self.assertEqual(result.frames, 3)
            self.assertTrue(run.stopped)
            self.assertEqual(len(run.commands), 2)
            self.assertEqual(run.commands[0], (-0.10, 11 * sign))
            self.assertTrue(all(t < 0 and s * sign > 0 for t, s in run.commands))
            self.assertEqual(run.samples[-1]["reverse_phase"], "arrived")

    def test_full_reverse_throttle_and_immediate_stop(self):
        run = Run([tape(), fork(center=160, end=160)])
        self.assertEqual(run.run(throttle=0.20).reason, "returned_to_y")
        self.assertEqual([t for t, _ in run.commands], [-0.20])
        with self.assertRaises(ValueError):
            route(throttle=0.21)

    def test_calibrated_reverse_matches_forward_duration(self):
        steps = [RouteStep(i * 100_000_000, 10, 0.15, i == 0, 0, 0) for i in range(5)]
        self.assertAlmostEqual(ReturnPath(steps, 0.18).ends[-1], 0.5)

    def test_long_recording_can_be_replayed(self):
        steps = [RouteStep(i * 100_000_000, 0, 0.15, i == 0, 0, 0) for i in range(700)]
        path = ReturnPath(steps, 0.18)
        self.assertEqual(path.at(65.05), steps[49])
        self.assertIsNone(path.at(71))

    def test_track_until_fork_well_after_replay(self):
        for branch, x in (("left", 95), ("right", 150)):
            car = Run([tape()] * 12 + [tape(center=x, end=x)] * 20 + [fork(210)])
            self.assertEqual(car.run(branch, throttle=0.20).reason, "returned_to_y")
            self.assertEqual(len(car.commands), 32)
            for sample in car.samples[:-1]:
                expected = -0.15 if sample["reverse_phase"] == "track" else -0.20
                self.assertEqual(sample["commanded_throttle"], expected)
            for sample in car.samples[12:-1]:
                self.assertEqual(sample["reverse_phase"], "track")
                self.assertIsNone(sample["replay_steering"])
                self.assertGreater(sample["steering_degrees"] * (x - 122), 0)
            self.assertTrue(car.stopped)

    def test_reverse_releases_turn_before_edge_even_during_recorded_fork(self):
        for branch, side in (("right", 1), ("left", -1)):
            positions = [160, 160, 160, 160, 190, 230, 286, 305]
            images = [tape(center=x, end=x) for x in
                      (160 + side * (p - 160) for p in positions)]
            car = Run(images + [EdgeRecoveryTests.fragment(side, 205)] + [fork()] * 3)
            self.assertEqual(car.run(branch, throttle=0.12).reason, "returned_to_y")
            self.assertLess(abs(car.commands[5][1]), abs(car.samples[5]["replay_steering"]))
            for sample in car.samples[6:9]:
                self.assertLess(sample["steering_degrees"] * side, 0)
            self.assertEqual(car.samples[8]["edge_recovery"], "partial")

    def test_end_of_replay_requires_visible_edge_and_keeps_deadline(self):
        approach = [tape()] * 6 + EdgeRecoveryTests.approach(1)
        partial = EdgeRecoveryTests.fragment(1, 205)
        car = Run(approach + [partial] * 6)
        self.assertEqual(car.run(throttle=0.12).reason, "edge_lost")
        self.assertIsNone(car.samples[10]["replay_steering"])
        self.assertEqual(len(car.commands), 14)
        self.assertLess(car.commands[-1][1], 0)
        blank = Run(approach + [np.full_like(tape(), 225)])
        self.assertEqual(blank.run(throttle=0.12).reason, "edge_lost")
        self.assertEqual(len(blank.commands), 10)

    def test_parallel_stripes_do_not_confirm_arrival(self):
        image = tape(120)
        image[:90, 30:50] = 20
        image[:90, 190:210] = 20
        self.assertNotEqual(ReverseDetector().detect(image, "right").reason, "y_junction")

    def test_camera_loss_timeout_and_exhaustion_stop(self):
        blank = np.full((240, 320, 3), 225, np.uint8)
        for run, reason in [(Run([blank] * 8), "acquisition_timeout"),
                            (Run([tape()], age=0.3), "stale_frame"),
                            (Run([tape()] * 15 + [blank]), "no_candidate"),
                            (Run([tape()] * 55), "reverse_timeout")]:
            self.assertEqual(run.run().reason, reason)
            self.assertTrue(run.stopped)
            self.assertIsNone(run.samples[-1]["steering_degrees"])
        run = Run([tape()] * 5)
        self.assertEqual(run.run(duration=0.25).reason, "reverse_timeout")
        self.assertTrue(run.stopped)

    def run_from_endpoint(self, images, limit=1.25):
        car = Run(images)
        # Last three commands match a straight stop. The whole route is
        # shorter than the search, so consuming it early would lose the Y.
        steps = [RouteStep(i * 100_000_000, angle, 0.1, i == 0, 0.10, -3)
                 for i, angle in enumerate((19, 10, 2.4, 1.9, 1.4))]
        with patch("navigation.reverse.monotonic", lambda: car.frame / 10), \
                patch("navigation.reverse.monotonic_ns", lambda: car.frame * 100_000_000):
            result = reverse_to_y(car, ReverseDetector(), ReturnPath(steps, 0.15),
                                  "right", 5, drive=car, panel=car,
                                  acquire_seconds=limit, report=lambda _: None)
        self.assertTrue(car.stopped)
        return car, result

    def test_late_tape_does_not_consume_turn_commands(self):
        blank = np.full_like(tape(), 225)
        car, result = self.run_from_endpoint([blank] * 9 + [tape(210), tape(190)] + [fork()] * 3)
        self.assertEqual(result.reason, "returned_to_y")
        self.assertEqual(car.commands[:10], [(-0.15, 0.0)] * 10)
        self.assertEqual(car.commands[10], (-0.15, 1.4))
        self.assertEqual(car.samples[10]["replay_elapsed"], 0)
        self.assertAlmostEqual(car.samples[10]["motion_elapsed"], 1.0)

    def test_endpoint_search_is_bounded_and_can_be_disabled(self):
        blank = np.full_like(tape(), 225)
        for limit, count in ((0, 0), (0.5, 5), (1.25, 13)):
            car, result = self.run_from_endpoint([blank] * 15, limit)
            self.assertEqual(result.reason, "acquisition_timeout")
            self.assertEqual(len(car.commands), count)
        car, result = self.run_from_endpoint([blank, tape(), blank, tape(), blank, blank], 0.5)
        self.assertEqual(result.reason, "acquisition_timeout")
        self.assertEqual(len(car.commands), 5)

    def test_blank_start_replays_then_uses_visible_tape(self):
        blank = np.full_like(tape(), 225)
        shifted = tape(center=165, end=165)
        for branch, sign in (("right", 1), ("left", -1)):
            car = Run([blank, blank, shifted, shifted] + [fork()] * 3)
            self.assertEqual(car.run(branch, throttle=0.15).reason, "returned_to_y")
            self.assertEqual(car.commands[0], (-0.15, 11 * sign))
            self.assertEqual([s["reverse_phase"] for s in car.samples[:4]],
                             ["acquire", "acquire", "replay", "assist"])
            assisted = car.samples[3]
            # A stationary tape should not amplify a recorded turn.
            self.assertEqual(assisted["correction_degrees"], 0)
            self.assertAlmostEqual(assisted["steering_degrees"],
                                   assisted["replay_steering"] + assisted["correction_degrees"])
            self.assertTrue(car.stopped)

    def test_startup_window_cannot_reopen_or_replay_fork_blind(self):
        blank = np.full_like(tape(), 225)
        locked = Run([tape(), tape(), blank])
        self.assertEqual(locked.run().reason, "no_candidate")
        self.assertEqual(len(locked.commands), 2)
        self.assertTrue(locked.stopped)
        for throttle in (0.10, 0.15):
            car = Run([blank] * 9)
            self.assertEqual(car.run(throttle=throttle).reason, "acquisition_timeout")
            self.assertEqual(len(car.commands), 5)
            self.assertTrue(car.stopped)
        flicker = Run([blank, tape(), blank, tape(), blank, blank])
        self.assertEqual(flicker.run().reason, "acquisition_timeout")
        self.assertEqual(len(flicker.commands), 5)
        stale = Run([blank], age=0.30)
        self.assertEqual(stale.run().reason, "stale_frame")
        self.assertFalse(stale.commands)

    def test_camera_exception_stops_motor(self):
        run = Run([tape()])
        with self.assertRaises(StopIteration):
            run.run()
        self.assertTrue(run.stopped)

    def test_read_old_panel_and_reject_invalid_paths(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            rows = [dict(received_ns=i * 100_000_000, steering_degrees=12-i,
                         commanded_throttle=0.1, detection=dict(
                             reason="y_junction" if i == 1 else "line",
                             offset=0, path_heading_degrees=0)) for i in range(5)]
            (folder / "frames.jsonl").write_text("\n".join(map(json.dumps, rows)))
            steps = load_route(folder, "right")
            path = ReturnPath(steps, 0.12, time_scale=1.5)
            self.assertEqual(path.at(0.12).steering, 8)
            self.assertEqual(path.at(0.16).steering, 9)
            self.assertIsNone(path.at(0.7))
            for invalid in (steps[2:], steps[::-1], steps + [steps[-1]]):
                with self.assertRaises(ValueError):
                    ReturnPath(invalid, 0.10)
