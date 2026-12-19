"""Entry point for short manual drive checks and camera-guided line following."""

import argparse
from contextlib import ExitStack, nullcontext
from math import isfinite
from pathlib import Path
from time import sleep

from navigation.actuators import DriveController


def follow_line_command(args) -> int:
    # Keep camera and OpenCV imports out of drive-check.
    from navigation.camera.capture import CameraCapture
    from navigation.camera.line_detector import LineDetector
    from navigation.controller import SteeringController
    from navigation.navigator import follow_line
    from navigation.safety import DriveWatchdog

    controller = SteeringController(
        kp=args.kp,
        ki=0.0,  # Do not carry accumulated turn error onto the exit straight.
        kd=args.kp * 0.02 if args.branch else 0.0,
    )
    detector = LineDetector()
    monitor = nullcontext()
    if args.panel:
        from navigation.panel import Panel
        monitor = Panel(args.panel_host, args.panel_port)
    with monitor as panel:
        if panel:
            print(f"Panel: http://{args.panel_host}:{args.panel_port}/")
            input("Open the panel, then press Enter here to start"
                  + (" WITH MOTOR enabled: " if args.drive else " (camera only): "))
        with ExitStack() as stack:
            camera = stack.enter_context(CameraCapture())
            guarded_drive = None
            if args.drive:
                drive = stack.enter_context(DriveController())
                guarded_drive = stack.enter_context(DriveWatchdog(drive))
            result = follow_line(camera, detector, controller, args.duration,
                                 args.throttle, drive=guarded_drive, panel=panel,
                                 debug_dir=args.debug_dir,
                                 corner_line_loss_seconds=args.corner_line_loss_seconds,
                                 branch=args.branch, left_turn_scale=args.left_turn_scale)
        if panel:
            print(f"Stopped: {result.reason}")
            panel.finish(result.reason)
            input("Review frames in the panel. Press Enter to close: ")
    print(f"Follow-line ended: {result.reason}; {result.frames} frames, "
          f"{result.elapsed_seconds:.2f} s")
    return 0 if result.reason == "duration_complete" else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Raspberry Pi car controller")
    commands = parser.add_subparsers(dest="command")
    drive_check = commands.add_parser(
        "drive-check", help="briefly test the motor and steering with wheels raised"
    )
    drive_check.add_argument("--throttle", type=float, default=0.0)
    drive_check.add_argument("--steering", type=float, default=0.0, help="degrees from center")
    drive_check.add_argument("--duration", type=float, default=1.0, help="seconds, at most 5")
    follow = commands.add_parser(
        "follow-line", help="briefly follow a visible black line; camera-only unless --drive"
    )
    follow.add_argument("--drive", action="store_true", help="enable motor and steering")
    follow.add_argument("--branch", choices=("left", "right"),
                        help="select a branch when the camera sees a Y junction")
    follow.add_argument("--left-turn-scale", type=float, default=1.15,
                        help="left fork entry multiplier only (0.8 to 1.5, default 1.15)")
    follow.add_argument("--duration", type=float, default=3.0, help="seconds, at most 10")
    follow.add_argument("--throttle", type=float, default=0.10,
                        help="forward throttle when --drive is set, 0.09 to 0.15")
    follow.add_argument("--kp", type=float, default=18.0,
                        help="steering degrees per unit line offset")
    follow.add_argument("--panel", action="store_true",
                        help="serve live views, record video and wait for terminal Enter")
    follow.add_argument("--panel-host", default="127.0.0.1",
                        help="bind address, defaults to loopback")
    follow.add_argument("--panel-port", type=int, default=8080)
    follow.add_argument("--debug-dir", type=Path,
                        help="save the last 120 annotated frames after the run")
    follow.add_argument("--corner-line-loss-seconds", type=float, default=0.5,
                        help="stop after this many seconds without a near line during a corner (0.5 to 3)")
    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        return 0

    if args.command == "follow-line":
        if not 0.8 <= args.left_turn_scale <= 1.5:
            parser.error("--left-turn-scale must be between 0.8 and 1.5")
        if args.panel and not 1 <= args.panel_port <= 65535:
            parser.error("--panel-port must be between 1 and 65535")
        if not isfinite(args.duration) or not 0 < args.duration <= 10:
            parser.error("--duration must be greater than 0 and at most 10 seconds")
        if not isfinite(args.throttle) or not 0.09 <= args.throttle <= 0.15:
            parser.error("--throttle must be between 0.09 and 0.15")
        if not isfinite(args.kp) or not 0 < args.kp <= 60:
            parser.error("--kp must be greater than 0 and at most 60")
        if (not isfinite(args.corner_line_loss_seconds)
                or not 0.5 <= args.corner_line_loss_seconds <= 3):
            parser.error("--corner-line-loss-seconds must be between 0.5 and 3")
        try:
            return follow_line_command(args)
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
