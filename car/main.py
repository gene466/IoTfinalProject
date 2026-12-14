"""Entry point for the car application.

Line following will be added after the camera pipeline is calibrated.
The explicit drive-check command exercises the working actuator wiring.
"""

import argparse
from math import isfinite
from time import sleep

from navigation.actuators import DriveController


def main() -> int:
    parser = argparse.ArgumentParser(description="Raspberry Pi car controller")
    commands = parser.add_subparsers(dest="command")
    drive_check = commands.add_parser(
        "drive-check", help="briefly test the motor and steering with wheels raised"
    )
    drive_check.add_argument("--throttle", type=float, default=0.0)
    drive_check.add_argument("--steering", type=float, default=0.0, help="degrees from center")
    drive_check.add_argument("--duration", type=float, default=1.0, help="seconds, at most 5")
    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        return 0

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
