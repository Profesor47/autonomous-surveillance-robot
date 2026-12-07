"""
Person detector using YOLOv8 (Ultralytics).

Returns bounding boxes for every "person" class found in a frame.
Falls back gracefully when the model file is absent (demo mode).
"""

from __future__ import annotations
import logging
from dataclasses import dataclass
from typing import List

import cv2
import numpy as np

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import config

logger = logging.getLogger(__name__)


@dataclass
class Detection:
    """Single person detection result."""
    x1: int
    y1: int
    x2: int
    y2: int
    confidence: float

    @property
    def centroid(self) -> tuple[int, int]:
        return ((self.x1 + self.x2) // 2, (self.y1 + self.y2) // 2)

    @property
    def crop_box(self) -> tuple[int, int, int, int]:
        """(x1, y1, x2, y2) safe for numpy slicing."""
        return self.x1, self.y1, self.x2, self.y2

    @property
    def area(self) -> int:
        return (self.x2 - self.x1) * (self.y2 - self.y1)

    def draw(self, frame: np.ndarray, color=(0, 255, 0), label: str = "Person") -> None:
        cv2.rectangle(frame, (self.x1, self.y1), (self.x2, self.y2), color, 2)
        cv2.putText(frame, f"{label} {self.confidence:.2f}",
                    (self.x1, self.y1 - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)


class PersonDetector:
    """
    Wraps a YOLOv8 model to detect people in a BGR OpenCV frame.

    Usage
    -----
    detector = PersonDetector()
    detections = detector.detect(frame)
    """

    def __init__(self) -> None:
        self._model = None
        self._load_model()

    # ── private ───────────────────────────────────────────────────────────────

    def _load_model(self) -> None:
        try:
            from ultralytics import YOLO
            self._model = YOLO(config.YOLO_MODEL)
            logger.info("YOLOv8 model loaded: %s", config.YOLO_MODEL)
        except Exception as exc:
            logger.warning("YOLOv8 not available (%s). Using HOG fallback.", exc)
            self._model = None

        # HOG fallback (always initialised)
        self._hog = cv2.HOGDescriptor()
        self._hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())

    # ── public ────────────────────────────────────────────────────────────────

    def detect(self, frame: np.ndarray) -> List[Detection]:
        """Return list of person detections for *frame* (BGR uint8)."""
        if self._model is not None:
            return self._detect_yolo(frame)
        return self._detect_hog(frame)

    # ── backends ──────────────────────────────────────────────────────────────

    def _detect_yolo(self, frame: np.ndarray) -> List[Detection]:
        results = self._model(frame, verbose=False, conf=config.YOLO_CONFIDENCE,
                              classes=[config.PERSON_CLASS_ID])
        detections: List[Detection] = []
        for result in results:
            for box in result.boxes:
                cls = int(box.cls[0])
                if cls != config.PERSON_CLASS_ID:
                    continue
                x1, y1, x2, y2 = map(int, box.xyxy[0])
                conf = float(box.conf[0])
                detections.append(Detection(x1, y1, x2, y2, conf))
        return detections

    def _detect_hog(self, frame: np.ndarray) -> List[Detection]:
        gray = cv2.resize(frame, (320, 240))
        boxes, weights = self._hog.detectMultiScale(
            gray, winStride=(8, 8), padding=(4, 4), scale=1.05
        )
        detections: List[Detection] = []
        scale_x = frame.shape[1] / 320
        scale_y = frame.shape[0] / 240
        for (x, y, w, h), w_val in zip(boxes, weights):
            x1 = int(x * scale_x)
            y1 = int(y * scale_y)
            x2 = int((x + w) * scale_x)
            y2 = int((y + h) * scale_y)
            detections.append(Detection(x1, y1, x2, y2, float(w_val[0])))
        return detections

    # ── helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def largest(detections: List[Detection]) -> Detection | None:
        """Return the detection with the largest bounding-box area (closest person)."""
        return max(detections, key=lambda d: d.area, default=None)
