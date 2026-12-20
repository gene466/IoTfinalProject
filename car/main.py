"""Entry point for short manual drive checks and camera-guided line following."""

import argparse
from contextlib import ExitStack, nullcontext
from math import isfinite
from pathlib import Path
from time import sleep

from navigation.actuators import DriveController

DIRECTION_CHANGE_PAUSE = 0.3


def run_after_y(args, camera, path, drive, panel, junction_image=None):
    from navigation.after_y import (enter_center_branch, enter_left_branch,
                                    enter_right_branch, reverse_to_start)
    from navigation.navigator import FollowResult
    from navigation.reverse import ReverseDetector, reverse_to_y

    target = args.after_y
    debug = args.debug_dir / "after_y" if args.debug_dir else None
    common = dict(drive=drive, panel=panel)
    forward = dict(throttle=args.throttle, kp=args.kp, left_turn_scale=args.left_turn_scale)
    if target == "home" and not path.stem_seconds:
        # Fail before moving if there is no outbound distance estimate.
        return FollowResult("missing_stem_route", 0, 0.0)
    if drive is not None:
        plan = "Enter center"
        if target != "center":
            final = "reverse home" if target == "home" else f"enter {target}"
            plan += f", reverse to the trident, then {final}"
        input(f"Stopped at the junction. {plan}. Check front and rear clearance. "
              "Press Enter to continue or Ctrl+C to cancel: ")
    center = enter_center_branch(
        camera, args.duration, junction_image=junction_image, stop_on_center=target != "center",
        debug_dir=debug / "center" if debug and target != "center" else debug, **forward, **common)
    if target == "center" or center.reason != "center_aligned":
        return center

    print("Center aligned. Reversing to the trident.")
    if drive is not None:
        sleep(DIRECTION_CHANGE_PAUSE)
    returned = reverse_to_y(camera, ReverseDetector(), path, "center", args.duration,
                            from_center=True, debug_dir=debug / "reverse" if debug else None,
                            **common)
    if returned.reason != "returned_to_y":
        return returned
    if target == "home":
        return reverse_to_start(camera, path, args.duration, debug_dir=debug, **common)
    print(f"Trident found. Entering {target}.")
    if drive is not None:
        sleep(DIRECTION_CHANGE_PAUSE)
    enter = {"left": enter_left_branch, "right": enter_right_branch}[target]
    return enter(camera, args.duration, junction_image=returned.junction_image,
                 debug_dir=debug, **forward, **common)


def follow_line_command(args) -> int:
    # Keep camera and OpenCV imports out of drive-check.
    from navigation.camera.capture import CameraCapture
    from navigation.camera.line_detector import LineDetector
    from navigation.controller import SteeringController
    from navigation.navigator import follow_line
    from navigation.safety import DriveWatchdog

    reverse_only = args.command == "reverse-to-y"
    route = None
    if reverse_only or args.return_to_y:
        from navigation.reverse import ReturnPath, ReverseDetector, load_route, reverse_to_y
        route = load_route(args.route, args.branch) if reverse_only else []
        if reverse_only:
            path = ReturnPath(route, args.reverse_throttle, args.reverse_time_scale)
    if not reverse_only:
        controller = SteeringController(kp=args.kp, kd=args.kp * 0.02 if args.branch else 0.0)
        detector = LineDetector()
    monitor = nullcontext()
    if args.panel:
        from navigation.panel import Panel
        monitor = Panel(args.panel_host, args.panel_port)
    with monitor as panel:
        if panel:
            print(f"Panel: http://{args.panel_host}:{args.panel_port}/")
            if not (reverse_only and args.drive):
                input("Open the panel, then press Enter here to start"
                      + (" WITH MOTOR enabled: " if args.drive else " (camera only): "))
        with ExitStack() as stack:
            camera = stack.enter_context(CameraCapture())
            guarded_drive = None
            if args.drive:
                drive = stack.enter_context(DriveController())
                guarded_drive = stack.enter_context(DriveWatchdog(drive))
            if not reverse_only:
                result = follow_line(camera, detector, controller, args.duration,
                                     args.throttle, drive=guarded_drive, panel=panel,
                                     debug_dir=args.debug_dir, route=route,
                                     corner_line_loss_seconds=args.corner_line_loss_seconds,
                                     branch=args.branch, left_turn_scale=args.left_turn_scale)
            success = ("duration_complete",)
            returning = reverse_only
            if not reverse_only and args.return_to_y:
                print(f"Forward stopped: {result.reason}")
                if result.reason in ("duration_complete", "short_line", "no_candidate") and route:
                    path = ReturnPath(route, args.reverse_throttle, args.reverse_time_scale)
                    returning = True
            if returning:
                success = ("returned_to_y",)
                if args.drive:
                    limit = args.reverse_acquire_seconds if path.straight_end else min(0.5, args.reverse_acquire_seconds)
                    print(f"Reverse startup: straight_end={path.straight_end}, search limit={limit:.2f}s")
                    input("Motor stopped. Reverse may start without visible tape. "
                          "Check front and rear clearance. "
                          "Press Enter to REVERSE or Ctrl+C to cancel: ")
                result = reverse_to_y(camera, ReverseDetector(), path, args.branch,
                                      args.duration, drive=guarded_drive, panel=panel,
                                      acquire_seconds=args.reverse_acquire_seconds,
                                      debug_dir=args.debug_dir / "reverse" if args.debug_dir else None)
                if result.reason == "returned_to_y" and args.after_y:
                    result = run_after_y(args, camera, path, guarded_drive, panel,
                                         junction_image=result.junction_image)
                    success = ("start_estimated",) if args.after_y == "home" else (
                        "duration_complete", "short_line")
        if panel:
            print(f"Stopped: {result.reason}")
            panel.finish(result.reason)
            input("Review frames in the panel. Press Enter to close: ")
    print(f"{args.command} ended: {result.reason}; {result.frames} frames, "
          f"{result.elapsed_seconds:.2f} s")
    return 0 if result.reason in success else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Raspberry Pi car controller")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("drive-test", help="drive forward for 3 seconds and backward for 3 seconds")
    drive_check = commands.add_parser(
        "drive-check", help="briefly test the motor and steering with wheels raised"
    )
    drive_check.add_argument("--throttle", type=float, default=0.0)
    drive_check.add_argument("--steering", type=float, default=0.0, help="degrees from center")
    drive_check.add_argument("--duration", type=float, default=1.0, help="seconds, at most 5")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--drive", action="store_true", help="enable motor and steering")
    common.add_argument("--duration", type=float,
                        help="optional time limit per stage in seconds (default: unlimited)")
    common.add_argument("--after-y", choices=("left", "center", "right", "home"),
                        help="enter center first, then reverse to the trident for left, right or home")
    common.add_argument("--left-turn-scale", type=float, default=1.15,
                        help="left fork entry multiplier only (0.8 to 1.5, default 1.15)")
    common.add_argument("--throttle", type=float, default=0.10,
                        help="forward throttle when --drive is set, 0.09 to 0.15")
    common.add_argument("--kp", type=float, default=18.0,
                        help="steering degrees per unit line offset")
    common.add_argument("--reverse-throttle", type=float, default=0.2,
                        help="reverse magnitude, 0.09 to 0.2 (default 0.2)")
    common.add_argument("--reverse-acquire-seconds", type=float, default=1.25,
                        help="time to find tape after a straight endpoint stop (0 to 2, default 1.25)")
    common.add_argument("--reverse-time-scale", type=float, default=1.0,
                        help="scale reverse replay duration, 0.5 to 2")
    common.add_argument("--panel", action="store_true",
                        help="serve live views, record video and wait for terminal Enter")
    common.add_argument("--panel-host", default="127.0.0.1")
    common.add_argument("--panel-port", type=int, default=8080)
    common.add_argument("--debug-dir", type=Path, help="directory for annotated frames")
    reverse = commands.add_parser("reverse-to-y", parents=[common],
                                  help="backtrack a previous forward panel recording")
    reverse.add_argument("--route", type=Path, required=True, help="panel directory or frames.jsonl")
    reverse.add_argument("--branch", choices=("left", "center", "right"), required=True)
    follow = commands.add_parser(
        "follow-line", parents=[common], help="follow a black line, camera-only unless --drive"
    )
    follow.add_argument("--branch", choices=("left", "center", "right"),
                        help="select an outgoing arm at the junction")
    follow.add_argument("--return-to-y", action="store_true",
                        help="keep the forward trace and offer a reverse run after stopping")
    follow.add_argument("--corner-line-loss-seconds", type=float, default=0.5,
                        help="stop after this many seconds without a near line during a corner (0.5 to 3)")
    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        return 0
    if args.command == "drive-test":
        try:
            with DriveController() as drive:
                try:
                    drive.set_steering(0.0)

                    print("Forward: throttle=0.15")
                    drive.set_throttle(0.15)
                    sleep(3)

                    drive.stop()
                    sleep(0.5)

                    print("Backward: throttle=-0.18")
                    drive.set_throttle(-0.18)
                    sleep(3)

                finally:
                    drive.stop()
                    print("Motor stopped")

        except KeyboardInterrupt:
            print("\nDrive test interrupted.")
            return 130

        return 0

    if args.command in ("follow-line", "reverse-to-y"):
        if not 0.09 <= args.reverse_throttle <= 0.2:
            parser.error("--reverse-throttle must be between 0.09 and 0.2")
        if not 0 <= args.reverse_acquire_seconds <= 2:
            parser.error("--reverse-acquire-seconds must be between 0 and 2")
        if not 0.5 <= args.reverse_time_scale <= 2:
            parser.error("--reverse-time-scale must be between 0.5 and 2")
        if args.command == "follow-line" and args.return_to_y and not args.branch:
            parser.error("--return-to-y requires --branch")
        if args.command == "follow-line" and args.after_y and not args.return_to_y:
            parser.error("--after-y requires --return-to-y with follow-line")
        if not 0.8 <= args.left_turn_scale <= 1.5:
            parser.error("--left-turn-scale must be between 0.8 and 1.5")
        if args.panel and not 1 <= args.panel_port <= 65535:
            parser.error("--panel-port must be between 1 and 65535")
        if args.duration is not None and (not isfinite(args.duration) or args.duration <= 0):
            parser.error("--duration must be a positive finite number of seconds")
        if not 0.09 <= args.throttle <= 0.15:
            parser.error("--throttle must be between 0.09 and 0.15")
        if not 0 < args.kp <= 60:
            parser.error("--kp must be greater than 0 and at most 60")
        if args.command == "follow-line" and not 0.5 <= args.corner_line_loss_seconds <= 3:
            parser.error("--corner-line-loss-seconds must be between 0.5 and 3")
        try:
            return follow_line_command(args)
        except (ValueError, OSError, KeyError, TypeError) as exc:
            print(f"Run failed: {exc}")
            return 1
        except KeyboardInterrupt:
            print("\nFollow-line interrupted; motor stopped.")
            return 130

    if not isfinite(args.duration) or not 0 < args.duration <= 5:
        parser.error("--duration must be greater than 0 and at most 5 seconds")

    try:
        with DriveController() as drive:
            drive.set_steering(args.steering)
            drive.set_throttle(args.throttle)
            sleep(args.duration)
    except KeyboardInterrupt:
        print("\nDrive check interrupted; motor stopped.")
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
