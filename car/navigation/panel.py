"""Read-only live camera panel for short, bounded follow-line runs."""

from dataclasses import asdict
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from queue import Queue, Empty
from threading import Thread

import cv2
import numpy as np

from navigation.camera.line_detector import draw_debug


def render(sample):
    image, detection = sample["image"], sample["detection"]
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    mask = cv2.inRange(gray, 0, detection.threshold)
    mask = cv2.cvtColor(mask, cv2.COLOR_GRAY2RGB)
    mask[detection.roi_top_y, :] = (0, 255, 255)
    views = np.hstack((image, draw_debug(image, detection), mask))
    return cv2.cvtColor(views, cv2.COLOR_RGB2BGR)


class Panel:
    def __init__(self, host, port, root=Path("data/panel")):
        self.host, self.port = host, port
        self.directory = root / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        self.pending = Queue(maxsize=5)
        self.frames = []
        self.dropped = 0
        self.reason = None
        self.error = None
        self.worker = Thread(target=self._encode, daemon=True)

    def __enter__(self):
        self.directory.mkdir(parents=True)
        page = Path(__file__).with_name("panel.html").read_bytes()
        panel = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                info = None
                if self.path == "/":
                    content, mime = page, "text/html; charset=utf-8"
                elif self.path == "/status":
                    content = json.dumps(dict(count=len(panel.frames), dropped=panel.dropped,
                                              reason=panel.reason, error=panel.error)).encode()
                    mime = "application/json"
                elif self.path.startswith("/frame/"):
                    try:
                        index = int(self.path[7:])
                        jpg, info = panel.frames[index]
                    except (ValueError, IndexError):
                        return self.send_error(404)
                    content, mime = jpg, "image/jpeg"
                else:
                    return self.send_error(404)
                self.send_response(200)
                if info is not None:
                    self.send_header("X-Frame", json.dumps(info))
                self.send_header("Content-Type", mime)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                try:
                    self.wfile.write(content)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.server = ThreadingHTTPServer((self.host, self.port), Handler)
        self.web = Thread(target=self.server.serve_forever, daemon=True)
        self.web.start()
        self.worker.start()
        return self

    def submit(self, received_ns, sample):
        # CameraCapture provides independent copies. Never wait for JPEG or HTTP.
        if self.pending.full():
            try:
                self.pending.get_nowait()
                self.dropped += 1
            except Empty:
                pass
        self.pending.put_nowait((received_ns, sample))

    def _encode(self):
        while (item := self.pending.get()) is not None:
            received_ns, sample = item
            try:
                ok, encoded = cv2.imencode(".jpg", render(sample),
                                           [cv2.IMWRITE_JPEG_QUALITY, 87])
                if not ok:
                    raise RuntimeError("JPEG encoding failed")
                info = {k: v for k, v in sample.items() if k != "image"}
                info["detection"] = asdict(sample["detection"])
                info["received_ns"] = received_ns
                self.frames.append((encoded.tobytes(), info))
            except Exception as exc:
                self.error = str(exc)
                self.dropped += 1

    def finish(self, reason):
        if self.reason is not None:
            return
        self.pending.put(None)
        self.worker.join()
        self.reason = reason
        if self.error:
            print(f"Panel encoding error: {self.error}")
        if not self.frames:
            return
        # Export after stopping the motor. Keep true timestamps in the log.
        with (self.directory / "frames.jsonl").open("w", encoding="utf-8") as log:
            for _, info in self.frames:
                log.write(json.dumps(info) + "\n")
        (self.directory / "result.json").write_text(
            json.dumps(dict(reason=reason, dropped=self.dropped, error=self.error)),
            encoding="utf-8")
        elapsed = (self.frames[-1][1]["received_ns"] - self.frames[0][1]["received_ns"]) / 1e9
        fps = (len(self.frames) - 1) / elapsed if elapsed > 0 else 15
        video = self.directory / "run.avi"
        writer = cv2.VideoWriter()
        try:
            for jpg, _ in self.frames:
                frame = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
                if not writer.isOpened():
                    if not writer.open(str(video), cv2.VideoWriter_fourcc(*"MJPG"),
                                       max(1, min(60, fps)), frame.shape[1::-1]):
                        raise RuntimeError(f"Cannot open {video} for MJPEG recording")
                writer.write(frame)
        finally:
            writer.release()
        print(f"Recorded {len(self.frames)} frames ({self.dropped} dropped): {video.resolve()}")

    def __exit__(self, exc_type, exc, traceback):
        try:
            if self.reason is None:
                self.finish("interrupted" if exc_type is KeyboardInterrupt else "aborted")
        finally:
            self.server.shutdown()
            self.server.server_close()
            self.web.join()
