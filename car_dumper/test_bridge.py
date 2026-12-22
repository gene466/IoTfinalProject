import unittest
from datetime import datetime, timedelta, timezone

from car_dumper.bridge import parse_command, result


class DumperCommandTests(unittest.TestCase):
    def test_only_fresh_matching_unload_command_is_accepted(self):
        now = datetime(2026, 12, 22, tzinfo=timezone.utc)
        command = dict(command="unload", task_id="task-a", command_id="task-a",
                       target="bin01", expires_at=(now + timedelta(seconds=30)).isoformat())
        self.assertEqual(parse_command(command, now), command)
        for update in (dict(command="left"), dict(command_id="other"),
                       dict(target="bin03"), dict(expires_at=now.isoformat()),
                       dict(expires_at=(now + timedelta(minutes=5)).isoformat())):
            self.assertIsNone(parse_command({**command, **update}, now))

    def test_result_correlates_with_task(self):
        command = dict(task_id="task-a", target="bin02")
        payload = result(command, "completed")
        self.assertEqual((payload["device_id"], payload["command_id"], payload["target"]),
                         ("car01-dumper", "task-a", "bin02"))


if __name__ == "__main__":
    unittest.main()
