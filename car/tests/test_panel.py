"""Exercise the panel with real OpenCV and a local HTTP client, no GPIO."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic_ns
from types import SimpleNamespace
import unittest
from urllib.request import urlopen

import cv2
import numpy as np

from navigation.camera.line_detector import LineDetector
from navigation.controller import SteeringController
from navigation.navigator import follow_line
from navigation.panel import Panel


class PanelTests(unittest.TestCase):
    def test_record_and_review_line_loss(self):
        image = np.full((240, 320, 3), 225, np.uint8)
        image[:, 112:133] = 20
        frames = iter([image, np.full_like(image, 225)])

        def capture():
            return SimpleNamespace(image=next(frames), frame_id=1,
                                   received_at_ns=monotonic_ns())

        with TemporaryDirectory() as folder, Panel("127.0.0.1", 0, Path(folder)) as panel:
            base = f"http://127.0.0.1:{panel.server.server_port}"
            with urlopen(base + "/", timeout=3) as page:
                self.assertIn(b"/status", page.read())
            result = follow_line(SimpleNamespace(capture_frame=capture), LineDetector(),
                                 SteeringController(), 3, 0.1, panel=panel,
                                 report=lambda message: None)
            self.assertEqual(result.reason, "no_candidate")
            panel.finish(result.reason)
            with urlopen(base + "/status", timeout=3) as response:
                status = json.load(response)
                self.assertEqual(status["count"], 2)
                self.assertEqual(status["reason"], result.reason)
                self.assertIsNone(status["error"])
            with urlopen(base + "/frame/1", timeout=3) as response:
                data = json.loads(response.headers["X-Frame"])
                self.assertFalse(data["detection"]["found"])
                self.assertIsNone(data["steering_degrees"])
                self.assertTrue(response.read().startswith(b"\xff\xd8"))
            video = cv2.VideoCapture(str(panel.directory / "run.avi"))
            try:
                ok, view = video.read()
                self.assertTrue(ok)
                self.assertEqual(view.shape, (240, 960, 3))
                self.assertLess(view[160, 122, 0], 50)
                self.assertGreater(view[160, 640+122, 0], 200)
                self.assertLess(video.read()[1][160, 640+122, 0], 50)
                self.assertFalse(video.read()[0])
            finally:
                video.release()
            self.assertEqual(len((panel.directory / "frames.jsonl").read_text().splitlines()), 2)
