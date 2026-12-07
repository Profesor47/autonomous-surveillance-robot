"""
Camera capture wrapper.

Provides a thread-safe, buffered frame source so the main pipeline
always gets the latest frame without waiting for the camera's internal
buffer to drain.
"""

from __future__ import annotations
import logging
import threading
import time
from typing import Optional

import cv2
import numpy as np

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import config

logger = logging.getLogger(__name__)


class Camera:
    """
    Continuously reads frames from a webcam in a background thread.

    Usage
    -----
    cam = Camera()
    cam.start()
    frame = cam.read()      # latest BGR frame or None
    cam.stop()
    """

    def __init__(self, index: int = config.CAMERA_INDEX) -> None:
        self._index  = index
        self._cap:   Optional[cv2.VideoCapture] = None
        self._frame: Optional[np.ndarray] = None
        self._lock   = threading.Lock()
        self._running = False
        self._thread: Optional[threading.Thread] = None

    # ── lifecycle ─────────────────────────────────────────────────────────────

    def start(self) -> "Camera":
        self._cap = cv2.VideoCapture(self._index)
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH,  config.FRAME_WIDTH)
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.FRAME_HEIGHT)
        self._cap.set(cv2.CAP_PROP_FPS,          config.FRAME_FPS)

        if not self._cap.isOpened():
            raise RuntimeError(f"Cannot open camera index {self._index}")

        self._running = True
        self._thread  = threading.Thread(target=self._capture_loop,
                                          daemon=True, name="camera")
        self._thread.start()
        logger.info("Camera %d started (%dx%d @ %d fps)",
                    self._index, config.FRAME_WIDTH, config.FRAME_HEIGHT, config.FRAME_FPS)
        return self

    def stop(self) -> None:
        self._running = False
        if self._thread:
            self._thread.join(timeout=2.0)
        if self._cap:
            self._cap.release()
        logger.info("Camera stopped.")

    # ── background thread ─────────────────────────────────────────────────────

    def _capture_loop(self) -> None:
        while self._running:
            ok, frame = self._cap.read()
            if ok:
                with self._lock:
                    self._frame = frame
            else:
                logger.warning("Camera read failed – retrying…")
                time.sleep(0.1)

    # ── public ────────────────────────────────────────────────────────────────

    def read(self) -> Optional[np.ndarray]:
        """Return latest BGR frame (or None if not yet available)."""
        with self._lock:
            return self._frame.copy() if self._frame is not None else None

    @property
    def is_open(self) -> bool:
        return self._running and (self._cap is not None) and self._cap.isOpened()
