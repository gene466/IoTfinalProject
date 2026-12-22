"""One bottom-door dump cycle, driven by ultrasonic readings."""
from dataclasses import dataclass


@dataclass
class DumpCycle:
    empty_cm: float = 13.0
    floor_cm: float = 26.0
    empty_timeout: float = 20.0
    close_timeout: float = 6.0
    task_id: str = ""
    phase: str = "idle"
    since: float = 0.0
    count: int = 0

    @property
    def threshold(self):
        return (self.empty_cm + self.floor_cm) / 2

    def start(self, task_id, now):
        if self.phase != "idle":
            return []
        self.task_id = task_id
        self.phase = "open"
        self.since = now
        self.count = 0
        return ["OPEN"]

    def sample(self, distance, now):
        if self.phase == "open":
            # Two readings distinguish the floor from a single noisy echo.
            self.count = self.count + 1 if distance is not None and distance >= self.threshold else 0
            if now - self.since >= 1 and self.count >= 2:
                self.phase, self.since, self.count = "closing", now, 0
                return ["CLOSE"]
            if now - self.since >= self.empty_timeout:
                self.phase = "failed"
                return ["CLOSE", "failed:empty_timeout"]
        elif self.phase == "closing":
            if now - self.since >= 1:
                self.count = self.count + 1 if distance is not None and distance < self.threshold else 0
                if self.count >= 2:
                    self.phase = "completed"
                    return ["completed"]
            if now - self.since >= self.close_timeout:
                self.phase = "failed"
                return ["failed:close_timeout"]
        return []
