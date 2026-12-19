import unittest
from bridge import measure


class Calibration(unittest.TestCase):
    def test_calibration(self):
        for cm, expected in [(40, 0), (35, 0), (25, 33), (20, 50), (11, 80), (5, 100), (3, 100)]:
            self.assertEqual(measure('{"distance_cm":%d}' % cm, 35, 5)["fill_level"], expected)

    def test_bad_reading(self):
        for line in ["", "[]", '{"error":"no_echo"}', '{"distance_cm":0}',
                     '{"distance_cm":NaN}', '{"distance_cm":400}']:
            with self.assertRaises(ValueError):
                measure(line, 35, 5)
