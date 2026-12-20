"""Post-reverse actions with a simulated 10 FPS camera and drive."""

from contextlib import ExitStack, nullcontext, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import cv2
import numpy as np

import main
from test_fork_entry import close_fork
from test_reverse import Run, fork, tape

from navigation.after_y import (enter_center_branch, enter_left_branch,
                                enter_right_branch, reverse_to_start)
from navigation.camera.line_detector import LineDetector
from navigation.navigator import FollowResult, RouteStep
from navigation.reverse import ReturnPath, ReverseDetector


def approach():
    return ReturnPath([RouteStep(i * 100_000_000, 0, 0.10, i in (4, 5), 0, 0)
                       for i in range(9)], 0.12)


def distant(x):
    image = fork(130, x, x)
    image[166:] = 225
    return image


def trident(y, x=122):
    image = fork(y, x, x)
    cv2.line(image, (x, 0), (x, y), (20, 20, 20), 25)
    return image


def simulate(car, action, duration=5, **options):
    home = action is reverse_to_start
    clock = "navigation.after_y" if home else "navigation.navigator"
    args = (car, approach(), duration) if home else (car, duration)
    with patch(clock + ".monotonic", lambda: car.frame / 10), \
            patch(clock + ".monotonic_ns", lambda: car.frame * 100_000_000):
        return action(*args, drive=car, panel=car, report=lambda _: None, **options)


def run_cli(car, args):
    """Use the same camera, drive and 10 FPS clock across every stage."""
    with ExitStack() as stack:
        stack.enter_context(patch("sys.argv", args))
        stack.enter_context(patch("builtins.input", return_value=""))
        stack.enter_context(patch("main.sleep"))
        for device in ("navigation.camera.capture.CameraCapture", "main.DriveController",
                       "navigation.safety.DriveWatchdog"):
            stack.enter_context(patch(device, return_value=nullcontext(car)))
        for module in ("navigation.navigator", "navigation.reverse", "navigation.after_y"):
            stack.enter_context(patch(module + ".monotonic", lambda: car.frame / 10))
            stack.enter_context(patch(module + ".monotonic_ns", lambda: car.frame * 100_000_000))
        if args[1] == "reverse-to-y":
            stack.enter_context(patch("navigation.reverse.load_route"))
            stack.enter_context(patch("navigation.reverse.ReturnPath", return_value=approach()))
        log = stack.enter_context(redirect_stdout(StringIO()))
        return main.main(), log.getvalue()


class AfterYTests(unittest.TestCase):
    def test_trident_selects_three_arms_and_anchors_reverse(self):
        image = trident(210, 148)
        detector = LineDetector()
        fits = [detector.detect(image, branch) for branch in ("left", "center", "right")]
        for fit in fits:
            self.assertEqual(fit.reason, "y_junction")
            self.assertEqual(len(fit.arms), 3)
        self.assertLess(fits[0].path_heading_degrees, -20)
        self.assertAlmostEqual(fits[1].path_heading_degrees, 0, delta=2)
        self.assertGreater(fits[2].path_heading_degrees, 20)
        result = Run([tape(), image]).run()
        self.assertEqual(result.reason, "returned_to_y")
        np.testing.assert_array_equal(result.junction_image, image)

    def test_selected_center_survives_an_obscured_frame_and_another_fork(self):
        target = tape(center=139, end=139)
        distractor = tape(center=52, end=52)
        multiple = np.minimum(target, distractor)
        occluded = multiple.copy()
        occluded[175:, 120:160] = 225
        another_fork = fork(120, 52, 52)
        car = Run([trident(220), target, multiple] + [occluded] * 5
                  + [np.minimum(target, another_fork)] + [target] * 3 + [tape(180, 139, 139)])
        self.assertEqual(simulate(car, enter_center_branch).reason, "short_line")
        for i in (1, 2, 8, 9, 10, 11):
            self.assertAlmostEqual(car.samples[i]["detection"].center_x, 139, delta=3)
        for frame in car.samples[3:8]:
            self.assertEqual(frame["fork_phase"], "seek_arm")
            self.assertGreater(frame["commanded_throttle"], 0)
        self.assertTrue(car.stopped)

    def test_resume_uses_reverse_geometry_when_the_first_live_frame_is_blank(self):
        stop_image = trident(230)
        blank = np.full_like(stop_image, 225)
        car = Run([blank] + [tape()] * 4 + [tape(180)])
        self.assertEqual(simulate(car, enter_center_branch, junction_image=stop_image).reason,
                         "short_line")
        self.assertEqual(car.samples[0]["fork_phase"], "seek_arm")
        self.assertTrue(car.stopped)

    def test_center_entry_uses_the_slanted_middle_arm_instead_of_the_offset_stem(self):
        junction = np.full_like(tape(), 225)
        for point in ((10, 30), (105, 0), (216, 0), (263, 239)):
            cv2.line(junction, (245, 165), point, (20, 20, 20), 25)
        middle = np.minimum(tape(center=250, end=55), tape(center=23, end=23))
        blank = np.full_like(tape(), 225)
        # Shape from the last panel view, where one arm clips the left edge.
        shifted = blank.copy()
        outline = [(16, 0), (68, 0), (165, 131), (200, 0), (247, 0), (232, 132),
                   (230, 221), (298, 325), (202, 325), (141, 218), (132, 223), (0, 164),
                   (0, 117), (107, 160)]
        polygon = np.rint(np.asarray(outline) * (319 / 434, 239 / 325)).astype(np.int32)
        cv2.fillPoly(shifted, [polygon], (25, 25, 25))
        car = Run([junction] * 3 + [middle, blank, shifted, tape(center=170, end=60),
                                    tape(center=145, end=90), tape(center=123, end=105)]
                  + [tape()] * 4 + [tape(180)])
        result = simulate(car, enter_center_branch, throttle=0.15, junction_image=junction)
        self.assertEqual(result.reason, "short_line")
        self.assertEqual([s["fork_phase"] for s in car.samples[:6]],
                         ["turn", "turn", "turn", "turn", "seek_arm", "track_arm"])
        self.assertTrue(all(0 < throttle <= 0.10 and steering < 0
                            for throttle, steering in car.commands[:6]))
        self.assertTrue(car.stopped)

    def test_distant_fork_stops_reverse_without_changing_normal_approach(self):
        for x in (52, 215):
            image = distant(x)
            self.assertNotEqual(LineDetector().detect(image, "left").reason, "y_junction")
            d = ReverseDetector().detect(image, "right")
            self.assertFalse(d.near_visible)
            self.assertAlmostEqual(d.junction_offset, (x - 122) / 159.5, delta=0.02)
            car = Run([tape(), image])
            self.assertEqual(car.run().reason, "returned_to_y")
            self.assertEqual(len(car.commands), 1)
            self.assertTrue(car.stopped)

    def test_fork_location_and_requested_branch_are_independent(self):
        for x in (52, 215):
            for action, side in ((enter_left_branch, -1), (enter_right_branch, 1)):
                with self.subTest(x=x, action=action):
                    car = Run([distant(x), fork(160, x, x), fork(185), fork(220),
                               tape(), tape(), tape(), tape(180)])
                    self.assertEqual(simulate(car, action).reason, "short_line")
                    self.assertTrue(car.stopped)
                    self.assertEqual(car.samples[0]["fork_phase"], "rejoin")
                    self.assertGreater(car.commands[0][1] * (x - 122), 0)
                    self.assertGreater(car.commands[3][1] * side, 0)
                    self.assertEqual(car.samples[6]["fork_phase"], "aligned")
                    self.assertTrue(all(0 < t <= 0.10 and abs(s) <= 30 for t, s in car.commands))

    def test_close_shifted_v_uses_the_selected_arm_before_the_join_leaves_view(self):
        for action, side in ((enter_left_branch, -1), (enter_right_branch, 1)):
            image = close_fork()[:, ::-1].copy()
            car = Run([image] + [np.full_like(image, 225)] * 5)
            self.assertEqual(simulate(car, action).reason, "committed_turn_line_lost")
            self.assertLessEqual(len(car.commands), 4)
            self.assertEqual(car.samples[0]["fork_phase"], "turn")
            self.assertGreater(car.commands[0][1] * side, 0)
            self.assertTrue(car.stopped)

    def test_retry_tracks_displaced_arm_until_centred(self):
        for action, side in ((enter_left_branch, -1), (enter_right_branch, 1)):
            x = 122 + side * 85
            car = Run([fork(220), np.full_like(tape(), 225)] +
                      [tape(center=x, end=x)] * 5 + [tape()] * 3 + [tape(180)])
            self.assertEqual(simulate(car, action, throttle=0.15).reason, "short_line")
            self.assertEqual(car.commands[1], (0.10, side * 30))
            self.assertEqual(car.commands[2:7], [(0.15, side * 30)] * 5)
            self.assertTrue(car.stopped)

    def test_retry_follows_slanted_arm_through_offset_and_countersteering(self):
        for action, side in ((enter_left_branch, -1), (enter_right_branch, 1)):
            x = 122 + side * 58
            arm = tape(center=x, end=x + side * 240)
            other = 260 if side < 0 else 10
            arm[:, other:other + 20] = 20
            shifted = 122 - side * 60
            car = Run([distant(122)] * 2 + [np.full_like(arm, 225), arm,
                       tape(center=122 - side * 18, end=122 + side * 120),
                       tape(center=shifted, end=shifted)] + [tape()] * 3 + [tape(180)])
            self.assertEqual(simulate(car, action).reason, "short_line")
            self.assertEqual(car.samples[3]["detection"].reason, "selected_branch")
            self.assertEqual([s["fork_phase"] for s in car.samples[2:9]],
                             ["seek_arm", "track_arm", "track_arm", "recenter",
                              "verify", "verify", "aligned"])
            self.assertLess(side * car.commands[5][1], 0)

    def test_opposite_stripe_after_selected_arm_does_not_steal_turn(self):
        for action, side in ((enter_left_branch, -1), (enter_right_branch, 1)):
            x = 122 + side * 40
            arm = tape(center=x, end=x + side * 240)
            other = 260 if side < 0 else 10
            arm[:, other:other + 20] = 20
            opposite = tape(center=122 - side * 95, end=122 - side * 95)
            start = [fork(220), arm, opposite]
            car = Run(start + [arm] + [tape()] * 3 + [tape(180)])
            self.assertEqual(simulate(car, action).reason, "short_line")
            self.assertEqual(car.samples[2]["fork_phase"], "seek_arm")
            self.assertEqual(car.commands[2], (0.10, side * 30))
            self.assertEqual(car.samples[3]["fork_phase"], "track_arm")
            car = Run(start + [opposite] * 5)
            self.assertEqual(simulate(car, action).reason, "committed_turn_line_lost")
            self.assertTrue(car.stopped)

    def test_near_stem_guides_rejoin_even_with_centred_merge(self):
        for side in (-1, 1):
            x = 122 + side * 90
            car = Run([fork(100, x, 122), tape()])
            self.assertEqual(simulate(car, enter_left_branch, 0.19, throttle=0.15).reason,
                             "branch_timeout")
            self.assertEqual(car.samples[0]["fork_phase"], "rejoin")
            self.assertEqual(car.commands[0][0], 0.15)
            self.assertGreater(side * car.commands[0][1], 18)

    def test_rejoin_drives_visible_stem_until_fork_is_recognized_again(self):
        clipped_fork = trident(38, 104)
        self.assertEqual(LineDetector().detect(clipped_fork, "right").reason, "line")
        for seed in (None, trident(230)):
            for action, side in ((enter_left_branch, -1), (enter_right_branch, 1)):
                stem_frames = 110
                car = Run([clipped_fork] * stem_frames + [trident(165), trident(220)]
                          + [tape()] * 4 + [tape(180)])
                self.assertEqual(simulate(car, action, duration=None, junction_image=seed).reason,
                                 "short_line")
                for i in range(stem_frames):
                    self.assertEqual(car.samples[i]["detection"].reason, "line")
                    self.assertEqual(car.samples[i]["fork_phase"], "rejoin")
                    self.assertGreater(car.commands[i][0], 0)
                    self.assertLess(car.commands[i][1], 0)
                self.assertEqual(car.samples[stem_frames]["fork_phase"], "turn")
                self.assertGreater(side * car.commands[stem_frames][1], 0)
                self.assertTrue(car.stopped)

    def test_rejoin_stops_when_tape_remains_lost(self):
        blank = np.full_like(tape(), 225)
        car = Run([tape()] + [blank] * 8)
        self.assertEqual(simulate(car, enter_left_branch).reason, "junction_lost")
        self.assertGreater(len(car.commands), 1)
        self.assertLess(len(car.commands), 9)
        self.assertTrue(car.stopped)

    def test_stale_frames_stop_and_home_requires_a_fresh_fork(self):
        for action in (enter_left_branch, enter_center_branch, enter_right_branch, reverse_to_start):
            car = Run([fork()], age=0.3)
            self.assertEqual(simulate(car, action).reason, "stale_frame")
            self.assertFalse(car.commands)
            self.assertTrue(car.stopped)
        car = Run([tape()])
        self.assertEqual(simulate(car, reverse_to_start).reason, "junction_lost")
        self.assertFalse(car.commands)
        self.assertTrue(car.stopped)
        car = Run([distant(52)] * 4)
        self.assertEqual(simulate(car, enter_right_branch, 0.35).reason, "branch_timeout")
        self.assertTrue(car.stopped)

    def test_home_uses_stem_then_only_the_outbound_approach_time(self):
        self.assertAlmostEqual(approach().stem_seconds, 0.4)
        for x in (52, 215):
            car = Run([distant(x), fork(220), fork(140), fork(90)] + [tape()] * 7)
            self.assertEqual(simulate(car, reverse_to_start).reason, "start_estimated")
            self.assertTrue(car.stopped)
            self.assertTrue(all(t < 0 and abs(s) <= 30 for t, s in car.commands))
            self.assertLess(car.commands[0][1] * (x - 122), 0)
            self.assertGreater(abs(car.commands[0][1]), 25)
            self.assertIsNone(car.samples[1]["detection"].path_heading_degrees)
            self.assertAlmostEqual(car.commands[2][1], 0, delta=0.1)
            self.assertEqual(car.samples[2]["reverse_phase"], "align_stem")
            self.assertAlmostEqual(car.samples[-1]["stem_elapsed"], 0.4)
            self.assertIsNone(car.samples[-1]["commanded_throttle"])

    def test_home_corrects_lateral_error_on_a_visible_parallel_stem(self):
        for side in (-1, 1):
            x = 122 + side * 80
            car = Run([fork(110, x, x), np.full_like(tape(), 225)])
            self.assertEqual(simulate(car, reverse_to_start).reason, "stem_lost")
            self.assertGreater(side * car.commands[0][1], 18)
            self.assertTrue(car.stopped)

    def test_home_stops_on_missing_or_discontinuous_stem_and_timeout(self):
        blank = np.full_like(tape(), 225)
        for images, reason in [([fork(), blank], "stem_lost"),
                               ([fork(220), tape()], "stem_lost"),
                               ([fork(), tape(center=240, end=240)], "stem_lost"),
                               ([fork(220)] * 14, "stem_acquisition_timeout")]:
            car = Run(images)
            self.assertEqual(simulate(car, reverse_to_start).reason, reason)
            self.assertTrue(car.stopped)
        car = Run([fork()] * 4)
        self.assertEqual(simulate(car, reverse_to_start, 0.35).reason, "reverse_timeout")
        self.assertTrue(car.stopped)
        car = Run([fork()])
        with self.assertRaises(StopIteration):
            simulate(car, reverse_to_start)
        self.assertTrue(car.stopped)

    def test_no_estimate_without_an_outbound_stem(self):
        path = ReturnPath([RouteStep(i * 100_000_000, 0, 0.1, i == 0, 0, 0)
                           for i in range(5)], 0.12)
        car = Run([])
        self.assertEqual(reverse_to_start(car, path, 5, drive=car).reason, "missing_stem_route")
        self.assertFalse(car.commands)
        self.assertTrue(car.stopped)

    def test_cli_dispatch_only_after_returned_to_y(self):
        for action, status, called in [("right", "returned_to_y", True),
                                       ("home", "reverse_timeout", False),
                                       (None, "returned_to_y", False)]:
            args = ["main.py", "reverse-to-y", "--branch", "left", "--route", "recording"]
            if action:
                args.extend(["--after-y", action])
            with patch("sys.argv", args), patch("navigation.reverse.load_route"), \
                    patch("navigation.reverse.ReturnPath", return_value=approach()), \
                    patch("navigation.camera.capture.CameraCapture", return_value=nullcontext()), \
                    patch("navigation.reverse.reverse_to_y") as reverse, \
                    patch("main.run_after_y") as run, patch("builtins.print"):
                reverse.return_value = FollowResult(status, 1, 0.1)
                run.return_value = FollowResult("short_line", 1, 0.1)
                self.assertEqual(main.main(), 0 if status == "returned_to_y" else 1)
                self.assertEqual(run.called, called)

    def test_positioning_needs_three_consecutive_straight_frames_after_the_fork(self):
        stem = [tape()] * 4
        displaced = tape(center=170, end=170)
        images = stem + [trident(210), tape(), tape(), displaced] + [tape()] * 3
        car = Run(images)
        result = simulate(car, enter_center_branch, stop_on_center=True)
        self.assertEqual(result.reason, "center_aligned")
        self.assertEqual(result.frames, len(images))
        self.assertTrue(car.stopped)
        self.assertIsNone(car.samples[-1]["steering_degrees"])

    def test_positioning_stops_if_center_is_too_short_or_times_out(self):
        for duration, ending, reason in ((5, tape(180), "center_not_aligned"),
                                         (0.35, tape(), "branch_timeout")):
            car = Run([trident(210), tape(), tape(), ending])
            result = simulate(car, enter_center_branch, duration, stop_on_center=True)
            self.assertEqual(result.reason, reason)
            self.assertTrue(car.stopped)

    def test_second_reverse_requires_trident_and_never_replays_outbound_arm(self):
        from navigation.reverse import reverse_to_y

        blank = np.full_like(tape(), 225)
        for images, duration, reason in (([blank], 5, "no_candidate"),
                                         ([fork(220)] + [tape()] * 7, 5, "trident_not_found"),
                                         ([tape()] * 3, 0.25, "reverse_timeout"),
                                         ([tape(), fork(220), trident(200)], 5, "returned_to_y")):
            car = Run(images)
            path = approach()
            with self.subTest(reason=reason), patch.object(path, "at", side_effect=AssertionError), \
                    patch("navigation.reverse.monotonic", lambda: car.frame / 10), \
                    patch("navigation.reverse.monotonic_ns", lambda: car.frame * 100_000_000):
                result = reverse_to_y(car, ReverseDetector(), path, "center", duration,
                                      from_center=True, drive=car, panel=car, report=lambda _: None)
                self.assertEqual(result.reason, reason)
                self.assertTrue(car.stopped)
                self.assertTrue(all(t == -0.12 for t, _ in car.commands))
                if reason == "returned_to_y":
                    np.testing.assert_array_equal(result.junction_image, images[-1])
                    self.assertEqual(car.samples[1]["reverse_phase"], "seek_trident")
                elif reason == "no_candidate":
                    self.assertFalse(car.commands)

    def test_recorded_route_uses_new_junction_and_separate_debug_directories(self):
        first, second = trident(210, 155), trident(210)
        car = Run([first, trident(220)] + [tape()] * 4 + [second])
        with TemporaryDirectory() as directory:
            args = ["main.py", "reverse-to-y", "--branch", "right", "--route", "recording",
                    "--after-y", "left", "--debug-dir", directory]
            with patch("navigation.after_y.enter_left_branch") as enter:
                enter.return_value = FollowResult("short_line", 1, 0.1)
                status, log = run_cli(car, args)
                self.assertEqual(status, 0, log)
                np.testing.assert_array_equal(enter.call_args.kwargs["junction_image"], second)
                self.assertIsNone(enter.call_args.kwargs["drive"])
                for stage in ("reverse", "after_y/center", "after_y/reverse"):
                    self.assertTrue((Path(directory) / stage / "results.jsonl").is_file())

    def test_failed_positioning_or_second_reverse_stops_before_destination(self):
        blank = np.full_like(tape(), 225)
        for target, ending, reason in (
                ("right", [tape(), tape(180)], "center_not_aligned"),
                ("home", [tape()] * 3 + [blank], "no_candidate"),
                ("right", [tape()] * 3 + [fork(220)] * 8, "trident_not_found")):
            car = Run([trident(210), trident(220)] + ending)
            args = ["main.py", "reverse-to-y", "--branch", "left", "--route", "recording",
                    "--after-y", target, "--drive"]
            with self.subTest(target=target, reason=reason), \
                    patch("navigation.after_y.enter_right_branch") as enter, \
                    patch("navigation.after_y.reverse_to_start") as home:
                status, log = run_cli(car, args)
                self.assertEqual(status, 1, log)
                self.assertIn(f"ended: {reason}", log)
                self.assertTrue(car.stopped)
                enter.assert_not_called()
                home.assert_not_called()

    def test_full_command_returns_via_center_for_each_destination(self):
        arm = [trident(160), trident(220)] + [tape()] * 4 + [tape(180)]
        home = [trident(160), trident(110), fork(80)] + [tape()] * 9
        for outbound, action in (("right", "left"), ("left", "right"), ("left", "left"),
                                 ("left", "center"), ("center", "home")):
            images = [tape()] * 4 + arm + [tape(), trident(210)]
            if action != "center":
                images += [trident(180), trident(220)] + [tape()] * 3
                images += [tape(), fork(220), trident(210)]
            images += home if action == "home" else arm
            car = Run(images)
            args = ["main.py", "follow-line", "--branch", outbound, "--return-to-y",
                    "--after-y", action, "--drive"]
            if action == "center":
                args.extend(["--duration", "60"])
            with self.subTest(outbound=outbound, action=action):
                status, log = run_cli(car, args)
                self.assertEqual(status, 0, log)
                self.assertIn("start_estimated" if action == "home" else "short_line", log)
                self.assertTrue(car.stopped)
                self.assertLess(car.commands[10][0], 0)
                throttle, steering = car.commands[11]
                self.assertGreater(throttle, 0)
                self.assertAlmostEqual(steering, 0, delta=1)
                if action == "center":
                    self.assertTrue(all(t > 0 for t, _ in car.commands[11:]))
                    continue
                self.assertTrue(all(t > 0 for t, _ in car.commands[11:15]))
                self.assertAlmostEqual(car.commands[15][1], 0, delta=1)
                self.assertEqual([t for t, _ in car.commands[15:17]], [-0.15, -0.15])
                if action == "home":
                    self.assertTrue(all(t < 0 for t, _ in car.commands[17:]))
                else:
                    self.assertGreater(car.commands[17][0], 0)
                    self.assertGreater(car.commands[17][1] * (-1 if action == "left" else 1), 0)
