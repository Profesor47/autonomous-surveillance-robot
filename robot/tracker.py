"""
Centroid-based intruder tracker.

The tracker keeps a running centroid of the intruder's bounding box and
commands the MotorController to keep the centroid centred in the frame.
"""

from __future__ import annotations
import logging
import time
from typing import Optional, Tuple

import cv2
import numpy as np

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import config
from models.detector import Detection
from robot.controller import MotorController, Direction

logger = logging.getLogger(__name__)

_LOST_TIMEOUT = 3.0   # seconds before "lost" state triggers a search spin


class IntruderTracker:
    """
    Keeps track of a single intruder using centroid steering.

    Parameters
    ----------
    motor : MotorController
    frame_width  : int   Width of the video frame in pixels.
    frame_height : int
    """

    def __init__(self,
                 motor: MotorController,
                 frame_width: int  = config.FRAME_WIDTH,
                 frame_height: int = config.FRAME_HEIGHT) -> None:
        self._motor    = motor
        self._fw       = frame_width
        self._fh       = frame_height
        self._cx       = frame_width  // 2   # frame centre-x
        self._cy       = frame_height // 2

        self._last_seen: float          = 0.0
        self._last_centroid: Optional[Tuple[int, int]] = None
        self._active   = False           # tracking on/off
        self._lost     = False

    # ── control ───────────────────────────────────────────────────────────────

    def start(self) -> None:
        self._active = True
        self._last_seen = time.time()
        logger.info("Tracker STARTED")

    def stop(self) -> None:
        self._active = False
        self._motor.stop()
        logger.info("Tracker STOPPED")

    # ── per-frame update ──────────────────────────────────────────────────────

    def update(self, detection: Optional[Detection]) -> None:
        """
        Call once per frame.

        Parameters
        ----------
        detection : Detection or None
            Intruder detection for this frame.  None means no intruder seen.
        """
        if not self._active:
            return

        if detection is not None:
            cx, cy = detection.centroid
            self._last_centroid = (cx, cy)
            self._last_seen     = time.time()
            self._lost          = False
            error = cx - self._cx     # positive → intruder is right of centre
            self._motor.steer(error)
        else:
            elapsed = time.time() - self._last_seen
            if elapsed > _LOST_TIMEOUT:
                self._handle_lost()

    def _handle_lost(self) -> None:
        if not self._lost:
            logger.info("Intruder lost – initiating search spin.")
            self._lost = True
        # Slow spin to search
        self._motor.turn_right(speed=35)

    # ── overlay ───────────────────────────────────────────────────────────────

    def draw_overlay(self, frame: np.ndarray) -> None:
        """Draw tracking aids onto *frame* in-place."""
        # Frame centre crosshair
        cv2.line(frame, (self._cx - 20, self._cy), (self._cx + 20, self._cy), (255, 255, 0), 1)
        cv2.line(frame, (self._cx, self._cy - 20), (self._cx, self._cy + 20), (255, 255, 0), 1)

        if self._last_centroid:
            cx, cy = self._last_centroid
            cv2.circle(frame, (cx, cy), 6, (0, 0, 255), -1)
            cv2.line(frame, (self._cx, self._cy), (cx, cy), (0, 0, 255), 1)
            label = "TRACKING" if not self._lost else "SEARCHING"
            color = (0, 0, 255) if not self._lost else (0, 165, 255)
            cv2.putText(frame, label, (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)

    # ── properties ────────────────────────────────────────────────────────────

    @property
    def is_active(self) -> bool:
        return self._active

    @property
    def is_lost(self) -> bool:
        return self._lost

    @property
    def last_centroid(self) -> Optional[Tuple[int, int]]:
        return self._last_centroid
