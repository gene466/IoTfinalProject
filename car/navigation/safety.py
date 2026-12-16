"""Stop the motor if the camera/control loop stops issuing commands."""

from math import isfinite
from threading import Event, Lock, Thread
from time import monotonic


class DriveWatchdog:
    """Serialize drive commands and stop the motor after a missed deadline."""

    def __init__(self, drive, timeout: float = 0.35) -> None:
        if not isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be positive and finite")
        self.drive = drive
        self.timeout = timeout
        self._lock = Lock()
        self._stop_event = Event()
        self._thread: Thread | None = None
        self._last_command: float | None = None
        self._tripped = False

    @property
    def tripped(self) -> bool:
        with self._lock:
            return self._tripped

    def __enter__(self):
        self._thread = Thread(target=self._watch, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join()
        self.stop()

    def command(self, throttle: float, steering: float) -> None:
        with self._lock:
            if self._tripped:
                raise RuntimeError("Drive watchdog timed out; motor was stopped")
            self.drive.set_steering(steering)
            self.drive.set_throttle(throttle)
            self._last_command = monotonic()

    def stop(self) -> None:
        with self._lock:
            self.drive.stop()
            self._last_command = None

    def _watch(self) -> None:
        while not self._stop_event.wait(0.02):
            with self._lock:
                if (self._last_command is not None and
                        monotonic() - self._last_command > self.timeout):
                    try:
                        self.drive.stop()
                    finally:
                        self._last_command = None
                        self._tripped = True
