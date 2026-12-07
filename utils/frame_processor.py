"""
Frame annotation helpers.

Centralises all the OpenCV drawing so other modules stay clean.
"""

from __future__ import annotations
import time
from typing import Optional

import cv2
import numpy as np

from models.detector import Detection


def annotate_frame(
    frame: np.ndarray,
    detections: list[Detection],
    intruder_detection: Optional[Detection],
    intruder_confidence: float,
    mode: str,
    obstacle_dist_cm: float,
    fps: float,
) -> np.ndarray:
    """
    Draw all overlays onto *frame* and return it (modified in-place).

    Parameters
    ----------
    frame               : BGR ndarray
    detections          : all person detections this frame
    intruder_detection  : the detection classified as intruder (or None)
    intruder_confidence : classifier probability for intruder class
    mode                : "auto" | "manual"
    obstacle_dist_cm    : latest ultrasonic reading
    fps                 : current frames-per-second
    """
    h, w = frame.shape[:2]

    # ── All person boxes (green) ──────────────────────────────────────────────
    for det in detections:
        if det is not intruder_detection:
            det.draw(frame, color=(0, 200, 0), label="Person")

    # ── Intruder box (red, thicker) ───────────────────────────────────────────
    if intruder_detection is not None:
        x1, y1, x2, y2 = intruder_detection.crop_box
        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 0, 255), 3)
        label = f"INTRUDER  {intruder_confidence*100:.0f}%"
        cv2.putText(frame, label, (x1, y1 - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 255), 2)

        # Flashing red border when intruder detected
        t = time.time()
        if int(t * 2) % 2 == 0:
            cv2.rectangle(frame, (0, 0), (w - 1, h - 1), (0, 0, 255), 4)

    # ── HUD ───────────────────────────────────────────────────────────────────
    # Semi-transparent top bar
    overlay = frame.copy()
    cv2.rectangle(overlay, (0, 0), (w, 28), (0, 0, 0), -1)
    cv2.addWeighted(overlay, 0.55, frame, 0.45, 0, frame)

    ts    = time.strftime("%H:%M:%S")
    mode_label = f"MODE: {mode.upper()}"
    dist_label = f"DIST: {obstacle_dist_cm:.0f} cm"
    fps_label  = f"FPS: {fps:.1f}"

    hud_items = [(8, ts), (120, mode_label), (260, dist_label), (w - 90, fps_label)]
    for x, text in hud_items:
        cv2.putText(frame, text, (x, 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1)

    # Obstacle warning
    if obstacle_dist_cm < 30:
        cv2.putText(frame, "!! OBSTACLE !!", (w // 2 - 80, h - 15),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 165, 255), 2)

    return frame


def encode_jpeg(frame: np.ndarray, quality: int = 75) -> bytes:
    """Encode BGR frame to JPEG bytes."""
    ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError("JPEG encoding failed")
    return buf.tobytes()
