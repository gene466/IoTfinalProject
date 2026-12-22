import unittest

from dump_cycle import DumpCycle


class DumpCycleTests(unittest.TestCase):
    def test_open_empty_close(self):
        cycle = DumpCycle()
        self.assertEqual(cycle.start("task1", 0), ["OPEN"])
        self.assertEqual(cycle.sample(0, 0.5), [])  # Before the servo has moved.
        self.assertEqual(cycle.sample(20, 1), [])
        self.assertEqual(cycle.sample(0, 2), [])
        self.assertEqual(cycle.phase, "hold_open")
        self.assertEqual(cycle.sample(None, 2.9), [])
        self.assertEqual(cycle.sample(None, 3), ["CLOSE", "completed"])
        self.assertEqual(cycle.sample(0, 4), [])

    def test_timeout_without_empty_reading(self):
        cycle = DumpCycle()
        cycle.start("task1", 0)
        self.assertEqual(cycle.sample(None, 39), [])
        self.assertEqual(cycle.sample(1, 40), ["CLOSE", "failed:empty_timeout"])

    def test_zero_just_before_timeout_still_closes(self):
        cycle = DumpCycle()
        cycle.start("task1", 0)
        self.assertEqual(cycle.sample(0, 39), [])
        self.assertEqual(cycle.sample(None, 40), ["CLOSE", "completed"])


if __name__ == "__main__":
    unittest.main()
