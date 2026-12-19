import unittest

from dump_cycle import DumpCycle


class DumpCycleTests(unittest.TestCase):
    def test_open_empty_close(self):
        cycle = DumpCycle(13, 26)
        self.assertEqual(cycle.start("task1", 0), ["OPEN"])
        self.assertEqual(cycle.sample(13, 1), [])
        self.assertEqual(cycle.sample(26, 2), [])
        self.assertEqual(cycle.sample(26, 3), ["CLOSE"])
        self.assertEqual(cycle.sample(26, 4), [])
        self.assertEqual(cycle.sample(13, 5), [])
        self.assertEqual(cycle.sample(13, 6), ["completed"])

    def test_timeout_without_empty_reading(self):
        cycle = DumpCycle(13, 26)
        cycle.start("task1", 0)
        self.assertEqual(cycle.sample(None, 21), ["CLOSE", "failed:empty_timeout"])

    def test_stays_far_after_close(self):
        cycle = DumpCycle(13, 26)
        cycle.start("task1", 0)
        cycle.sample(26, 1)
        self.assertEqual(cycle.sample(26, 2), ["CLOSE"])
        self.assertEqual(cycle.sample(26, 9), ["failed:close_timeout"])


if __name__ == "__main__":
    unittest.main()
