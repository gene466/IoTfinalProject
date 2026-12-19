"""Check steering direction and stop behavior without Raspberry Pi hardware."""

from types import SimpleNamespace
import unittest
from time import monotonic_ns, sleep

from navigation.controller import SteeringController
from navigation.navigator import follow_line
from navigation.safety import DriveWatchdog


class FakeCamera:
    def __init__(self) -> None:
        self.frames = 0

    def capture_frame(self):
        self.frames += 1
        return SimpleNamespace(frame_id=self.frames,
                               image=SimpleNamespace(shape=(240, 320, 3)),
                               received_at_ns=monotonic_ns())


class FakeDetector:
    def __init__(self, *detections) -> None:
        self.detections = list(detections)

    def detect(self, _image):
        return self.detections.pop(0)


class FakeDrive:
    def __init__(self) -> None:
        self.commands = []
        self.stops = 0

    def command(self, throttle, steering) -> None:
        self.commands.append((throttle, steering))

    def stop(self) -> None:
        self.stops += 1


class FakeHardwareDrive:
    def __init__(self) -> None:
        self.throttle = 0.0
        self.steering = 0.0

    def set_steering(self, value) -> None:
        self.steering = value

    def set_throttle(self, value) -> None:
        self.throttle = value

    def stop(self) -> None:
        self.throttle = 0.0


def detection(found=True, near_visible=True, offset=0.0, reason="line",
              corner_direction=0, branch_heading_offset=None, junction_y=None,
              center_x=None, path_offset=None, path_heading_degrees=None):
    return SimpleNamespace(found=found, near_visible=near_visible,
                           offset=offset, reason=reason, center_x=center_x,
                           corner_direction=corner_direction,
                           branch_heading_offset=branch_heading_offset,
                           junction_y=junction_y, path_offset=path_offset,
                           path_heading_degrees=path_heading_degrees)


class NavigationTests(unittest.TestCase):
    def test_steering_sign_and_limit(self) -> None:
        controller = SteeringController(kp=60, smoothing=1)
        self.assertEqual(controller.update(1), 30)
        self.assertEqual(controller.update(-1), -30)
        self.assertEqual(controller.update(0), 0)

    def test_pid_integral_and_derivative(self) -> None:
        controller = SteeringController(kp=10, ki=2, kd=1, smoothing=1)
        first = controller.update(0.2, dt=0.1)
        second = controller.update(0.2, dt=0.1)
        self.assertGreater(second, first)
        self.assertLess(controller.update(0.1, dt=0.1), 1.0)
        controller.reset_error()
        self.assertGreater(controller.update(0.1, dt=0.1), 1.0)

    def test_exit_releases_turn_but_preserves_entry_smoothing(self) -> None:
        for side in (-1, 1):
            controller = SteeringController(kp=30)
            self.assertAlmostEqual(controller.update(side), side * 18)
            self.assertAlmostEqual(controller.update(0, unwind=True), side * 1.8)
            self.assertLess(side * controller.update(-side * 0.2, unwind=True), 0)

    def test_exit_corrects_near_drift_and_releases_branch_once(self) -> None:
        for branch, side in (("right", 1), ("left", -1)):
            requests = []
            straight = detection(reason="selected_branch", center_x=122, path_offset=0,
                                 path_heading_degrees=2)
            straight.single_track = True
            split = detection(reason="selected_branch", center_x=122, path_offset=0,
                              path_heading_degrees=2)
            split.single_track = False
            samples = iter([
                detection(reason="y_junction", center_x=122, path_offset=side * 0.6,
                          junction_y=100),
                detection(reason="selected_branch", center_x=122 - side * 64,
                          offset=-side * 0.4, path_offset=side * 0.1,
                          path_heading_degrees=side * 30),
                straight, straight, split, straight, straight, straight,
                detection(reason="line", center_x=122, path_offset=0),
                detection(False, False, None, "no_candidate"),
            ])

            def detect(image, branch=None):
                requests.append(branch)
                return next(samples)

            drive = FakeDrive()
            result = follow_line(FakeCamera(), SimpleNamespace(detect=detect),
                                 SteeringController(kp=30), 1, 0.1, drive=drive,
                                 report=lambda _: None, branch=branch)
            self.assertEqual(requests, [branch] * 8 + [None, None])
            self.assertGreater(side * drive.commands[0][1], 0)
            self.assertLess(side * drive.commands[1][1], 0)
            self.assertEqual(result.reason, "no_candidate")
            self.assertEqual(len(drive.commands), 9)
            self.assertEqual(drive.stops, 1)

    def test_zero_crossing_does_not_restore_turn_gain_or_accelerate(self):
        for throttle in (0.09, 0.15):
            samples = iter([
                detection(reason="y_junction", path_offset=0.8, center_x=122, junction_y=90),
                detection(reason="line", center_x=122, path_offset=0, path_heading_degrees=0),
                detection(reason="line", center_x=122, path_offset=-0.5, path_heading_degrees=-30),
                detection(reason="line", center_x=122, path_offset=0.5, path_heading_degrees=30),
                detection(False, False, None, "no_candidate"),
            ])
            drive = FakeDrive()
            result = follow_line(FakeCamera(), SimpleNamespace(detect=lambda *a, **kw: next(samples)),
                                 SteeringController(kp=30, smoothing=1), 1, throttle,
                                 drive=drive, report=lambda _: None, branch="right")
            self.assertEqual(result.reason, "no_candidate")
            self.assertEqual(drive.commands[0][1], 24)
            self.assertEqual([round(angle, 2) for _, angle in drive.commands[1:]], [0, -7, 4.2])
            self.assertTrue(all(t == min(throttle, 0.10) for t, _ in drive.commands[1:]))
            self.assertEqual(drive.stops, 1)

    def test_branch_slows_for_large_steering(self) -> None:
        class BranchDetector:
            def detect(self, _image, branch):
                return detection(reason="y_junction", path_offset=1.0,
                                 path_heading_degrees=40.0, junction_y=100)

        drive = FakeDrive()
        follow_line(FakeCamera(), BranchDetector(), SteeringController(kp=30),
                    0.02, 0.15, drive=drive, report=lambda _: None, branch="right")
        self.assertGreater(len(drive.commands), 0)
        self.assertGreaterEqual(drive.commands[0][0], 0.10)
        self.assertLess(drive.commands[0][0], 0.15)

    def test_requested_branch_controls_turn_despite_stem_offset(self) -> None:
        class BranchDetector:
            def __init__(self):
                self.requested = []

            def detect(self, _image, branch):
                self.requested.append(branch)
                heading = 0.7 if branch == "right" else -0.7
                return detection(offset=-0.28, reason="y_junction",
                                 branch_heading_offset=heading, junction_y=120,
                                 path_offset=heading)

        for branch, expected_sign in (("right", 1), ("left", -1)):
            detector = BranchDetector()
            drive = FakeDrive()
            result = follow_line(FakeCamera(), detector, SteeringController(kp=30),
                                 0.02, 0.1, drive=drive,
                                 report=lambda _: None, branch=branch)
            self.assertEqual(result.reason, "duration_complete")
            self.assertEqual(detector.requested[0], branch)
            self.assertGreater(len(drive.commands), 0)
            self.assertGreater(drive.commands[0][1] * expected_sign, 0)
            self.assertLess(abs(drive.commands[0][1]), 30.0)

    def test_other_line_is_not_followed_after_junction(self) -> None:
        class BranchDetector:
            def __init__(self):
                self.frames = 0

            def detect(self, _image, branch):
                self.frames += 1
                if self.frames == 1:
                    return detection(reason="y_junction", branch_heading_offset=-0.5,
                                     junction_y=80, path_offset=-0.5)
                return detection(offset=0.7, reason="line")

        drive = FakeDrive()
        result = follow_line(FakeCamera(), BranchDetector(),
                             SteeringController(kp=30), 1, 0.1, drive=drive,
                             report=lambda _: None, branch="left")
        self.assertEqual(result.reason, "selected_branch_lost")
        self.assertEqual(len(drive.commands), 1)
        self.assertLess(drive.commands[0][1], 0)
        self.assertGreaterEqual(drive.stops, 1)

    def test_continuous_line_is_followed_after_junction(self) -> None:
        class BranchDetector:
            def __init__(self):
                self.frames = 0

            def detect(self, _image, branch):
                self.frames += 1
                if self.frames == 1:
                    return detection(reason="y_junction", center_x=120,
                                     branch_heading_offset=0.5, junction_y=100,
                                     path_offset=0.5)
                if self.frames == 2:
                    return detection(reason="line", center_x=75, offset=-0.3)
                return detection(False, False, None, "no_candidate")

        drive = FakeDrive()
        result = follow_line(FakeCamera(), BranchDetector(),
                             SteeringController(kp=30), 1, 0.1, drive=drive,
                             report=lambda _: None, branch="right")
        self.assertEqual(result.reason, "no_candidate")
        self.assertEqual(len(drive.commands), 2)
        self.assertLess(drive.commands[1][1], drive.commands[0][1])

    def test_line_loss_stops_after_one_valid_frame(self) -> None:
        drive = FakeDrive()
        result = follow_line(FakeCamera(),
                             FakeDetector(detection(offset=0.5),
                                          detection(False, False, None, "no_candidate")),
                             SteeringController(), 3, 0.1, drive=drive, report=lambda _: None)
        self.assertEqual(result.reason, "no_candidate")
        self.assertEqual(len(drive.commands), 1)
        self.assertGreater(drive.commands[0][1], 0)
        self.assertGreaterEqual(drive.stops, 1)

    def test_side_exit_stops_before_command(self) -> None:
        drive = FakeDrive()
        result = follow_line(FakeCamera(),
                             FakeDetector(detection(True, False, -0.9, "line_exits_side")),
                             SteeringController(), 3, 0.1, drive=drive, report=lambda _: None)
        self.assertEqual(result.reason, "line_exits_side")
        self.assertEqual(drive.commands, [])
        self.assertGreaterEqual(drive.stops, 1)

    def test_corner_does_not_reacquire_the_old_straight_line(self) -> None:
        class SlowCamera(FakeCamera):
            def capture_frame(self):
                sleep(0.28)
                return super().capture_frame()

        drive = FakeDrive()
        results = [
            detection(offset=0.2, corner_direction=1),
            detection(offset=0.2), detection(offset=0.1), detection(offset=0.1),
            detection(False, False, None, "no_candidate"),
            detection(False, False, None, "no_candidate"),
        ]
        result = follow_line(SlowCamera(), FakeDetector(*results),
                             SteeringController(), 3, 0.1,
                             drive=drive, report=lambda _: None)
        self.assertEqual(result.reason, "corner_line_lost")
        self.assertEqual(drive.commands[0], (0.1, 30.0))
        self.assertEqual(drive.commands[1], (0.1, 30.0))
        self.assertEqual(drive.commands[3], (0.1, 30.0))
        self.assertGreaterEqual(drive.stops, 1)

    def test_corner_stops_after_line_disappears(self) -> None:
        class SlowCamera(FakeCamera):
            def capture_frame(self):
                sleep(0.28)
                return super().capture_frame()

        drive = FakeDrive()
        result = follow_line(
            SlowCamera(),
            FakeDetector(detection(offset=0.2, corner_direction=1),
                         detection(False, False, None, "no_candidate"),
                         detection(False, False, None, "no_candidate"),
                         detection(False, False, None, "no_candidate")),
            SteeringController(), 3, 0.15, drive=drive, report=lambda _: None,
        )
        self.assertEqual(result.reason, "corner_line_lost")
        self.assertEqual(len(drive.commands), 2)
        self.assertGreaterEqual(drive.stops, 1)

    def test_old_frame_stops_before_command(self) -> None:
        class OldCamera(FakeCamera):
            def capture_frame(self):
                frame = super().capture_frame()
                frame.received_at_ns -= 1_000_000_000
                return frame

        drive = FakeDrive()
        result = follow_line(OldCamera(), FakeDetector(detection()), SteeringController(),
                             3, 0.1, drive=drive, report=lambda _: None)
        self.assertEqual(result.reason, "stale_frame")
        self.assertEqual(drive.commands, [])
        self.assertGreaterEqual(drive.stops, 1)

    def test_camera_exception_still_stops(self) -> None:
        class BrokenCamera:
            def capture_frame(self):
                raise RuntimeError("camera failed")

        drive = FakeDrive()
        with self.assertRaisesRegex(RuntimeError, "camera failed"):
            follow_line(BrokenCamera(), FakeDetector(), SteeringController(),
                        3, 0.1, drive=drive, report=lambda _: None)
        self.assertGreaterEqual(drive.stops, 1)

    def test_watchdog_stops_when_updates_pause(self) -> None:
        hardware = FakeHardwareDrive()
        with DriveWatchdog(hardware, timeout=0.04) as guarded:
            guarded.command(0.1, 4)
            sleep(0.12)
            self.assertTrue(guarded.tripped)
            self.assertEqual(hardware.throttle, 0)
            with self.assertRaises(RuntimeError):
                guarded.command(0.1, 4)


if __name__ == "__main__":
    unittest.main()
