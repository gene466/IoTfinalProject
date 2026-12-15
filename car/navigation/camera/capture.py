"""Continuous, headless Picamera2 capture for the navigation camera.

The camera and image metadata come from the same Picamera2 request. No
motor or steering hardware is accessed by this module.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from time import monotonic_ns
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import numpy as np


@dataclass(frozen=True)
class CameraFrame:
    frame_id: int
    image: np.ndarray
    pixel_format: str
    width: int
    height: int
    sensor_timestamp_ns: int | None
    received_at_ns: int
    exposure_us: int | None
    analogue_gain: float | None
    metadata: dict[str, Any]


class CameraCapture:
    """Capture the latest 320x240 RGB888 frame at a requested 15 FPS.

    Width, height, and FPS are configurable test settings. Actual FPS,
    sensor mode, and NumPy channel order must be checked on the Raspberry Pi.
    """

    PIXEL_FORMAT = "RGB888"

    def __init__(self, width: int = 320, height: int = 240, fps: float = 15.0) -> None:
        if width <= 0 or height <= 0 or not isfinite(fps) or fps <= 0:
            raise ValueError("width, height, and fps must be positive")
        self.width = width
        self.height = height
        self.fps = fps
        self._camera = None
        self._frame_id = 0

    def __enter__(self) -> CameraCapture:
        from picamera2 import Picamera2

        camera = Picamera2()
        try:
            configuration = camera.create_video_configuration(
                main={"size": (self.width, self.height), "format": self.PIXEL_FORMAT},
                controls={"FrameRate": self.fps},
                display=None,
                queue=False,
            )
            camera.configure(configuration)
            camera.start()
        except BaseException:
            camera.close()
            raise
        self._camera = camera
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()

    def capture_frame(self, save_to: Path | None = None) -> CameraFrame:
        """Return an independent image copy and metadata from one request.

        If save_to is supplied, save a JPEG before the camera request is
        released. The caller should pass a .jpg destination.
        """
        if self._camera is None:
            raise RuntimeError("CameraCapture must be used inside a with block")

        request = self._camera.capture_request()
        received_at_ns = monotonic_ns()
        try:
            image = request.make_array("main").copy()
            metadata = dict(request.get_metadata())
            if save_to is not None:
                destination = Path(save_to)
                if destination.suffix.lower() not in (".jpg", ".jpeg"):
                    raise ValueError("save_to must be a JPEG path")
                destination.parent.mkdir(parents=True, exist_ok=True)
                try:
                    request.save("main", str(destination))
                except BaseException:
                    destination.unlink(missing_ok=True)
                    raise
        finally:
            request.release()

        self._frame_id += 1
        return CameraFrame(
            frame_id=self._frame_id,
            image=image,
            pixel_format=self.PIXEL_FORMAT,
            width=int(image.shape[1]),
            height=int(image.shape[0]),
            sensor_timestamp_ns=metadata.get("SensorTimestamp"),
            received_at_ns=received_at_ns,
            exposure_us=metadata.get("ExposureTime"),
            analogue_gain=metadata.get("AnalogueGain"),
            metadata=metadata,
        )

    def close(self) -> None:
        camera = self._camera
        self._camera = None
        if camera is not None:
            try:
                camera.stop()
            finally:
                camera.close()
