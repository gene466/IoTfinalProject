"""One bottom-door dump cycle, driven by ultrasonic readings."""
from dataclasses import dataclass


@dataclass
class DumpCycle:
    empty_timeout: float = 40.0
    hold_open_seconds: float = 1.0
    task_id: str = ""
    phase: str = "idle"
    since: float = 0.0
    empty_since: float = 0.0

    def start(self, task_id, now):
        if self.phase != "idle":
            return []
        self.task_id = task_id
        self.phase = "open"
        self.since = now
        self.empty_since = 0.0
        return ["OPEN"]

    def sample(self, fill_level, now):
        if self.phase == "open":
            if now - self.since >= self.empty_timeout:
                self.phase = "failed"
                return ["CLOSE", "failed:empty_timeout"]
            # Let the servo move before accepting a reading taken after OPEN.
            if now - self.since >= 1 and fill_level == 0:
                self.phase = "hold_open"
                self.empty_since = now
        elif self.phase == "hold_open" and now - self.empty_since >= self.hold_open_seconds:
            self.phase = "completed"
            return ["CLOSE", "completed"]
        return []
