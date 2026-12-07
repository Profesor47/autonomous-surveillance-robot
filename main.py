"""
Autonomous Robotic Surveillance System — Main Pipeline
=======================================================

Workflow (runs at camera frame-rate):

  Camera → YOLO detect persons → CNN classify each person
       → If intruder found:
             • Buzzer alert  (once per event)
             • Email alert   (once per cooldown window)
             • Save snapshot
             • Start tracker
       → Check obstacle sensor → steer / avoid
       → Flask shared-state updated → browser sees live feed + status

Run modes
---------
  python main.py              # full system (SIMULATE=1 by default)
  SIMULATE=0 python main.py   # real hardware (Raspberry Pi)
  python main.py --no-web     # headless (no Flask server)
  python main.py --show       # show OpenCV window locally
"""

from __future__ import annotations
import argparse
import logging
import os
import sys
import threading
import time

import cv2

# Ensure package root is on path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
from models.detector         import PersonDetector
from models.intruder_classifier import IntruderClassifier
from robot.controller        import MotorController
from robot.tracker           import IntruderTracker
from robot.obstacle_avoidance import UltrasonicSensor
from alerts.buzzer           import Buzzer
from alerts.email_alert      import EmailAlerter
from utils.camera            import Camera
from utils.frame_processor   import annotate_frame, encode_jpeg

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("main")


# ── Pipeline ──────────────────────────────────────────────────────────────────

class SurveillancePipeline:
    """
    Orchestrates all subsystems in a single processing loop.

    Parameters
    ----------
    enable_web  : bool   Start the Flask server in a background thread.
    show_window : bool   Open a local OpenCV display window.
    """

    def __init__(self, enable_web: bool = True, show_window: bool = False) -> None:
        self._enable_web  = enable_web
        self._show_window = show_window
        self._running     = False

        logger.info("Initialising subsystems (SIMULATE=%s)…", config.SIMULATE)

        # Subsystems
        self._camera     = Camera()
        self._detector   = PersonDetector()
        self._classifier = IntruderClassifier()
        self._motor      = MotorController()
        self._tracker    = IntruderTracker(self._motor)
        self._ultrasonic = UltrasonicSensor()
        self._buzzer     = Buzzer()
        self._emailer    = EmailAlerter()

        # Intruder state
        self._intruder_active = False   # True while intruder is in frame
        self._alert_sent      = False   # cleared when intruder leaves

        # FPS counter
        self._fps_t  = time.time()
        self._fps_n  = 0
        self._fps    = 0.0

        if enable_web:
            self._init_web()

    # ── web server ────────────────────────────────────────────────────────────

    def _init_web(self) -> None:
        from web.app import run_server, state as web_state
        self._web_state = web_state
        self._web_state.classifier_loaded = self._classifier.is_model_loaded()
        t = threading.Thread(target=run_server,
                             kwargs={"debug": False},
                             daemon=True, name="flask")
        t.start()
        logger.info("Flask server starting on http://%s:%d",
                    config.FLASK_HOST, config.FLASK_PORT)

    # ── main loop ─────────────────────────────────────────────────────────────

    def run(self) -> None:
        self._camera.start()
        self._ultrasonic.start()
        self._running = True
        logger.info("Pipeline running.  Press Ctrl+C to quit.")

        try:
            while self._running:
                frame = self._camera.read()
                if frame is None:
                    time.sleep(0.01)
                    continue

                self._process_frame(frame)

        except KeyboardInterrupt:
            logger.info("Shutdown requested.")
        finally:
            self._shutdown()

    # ── per-frame logic ───────────────────────────────────────────────────────

    def _process_frame(self, frame) -> None:
        # ── 1. Handle manual override ─────────────────────────────────────────
        mode = "auto"
        if self._enable_web:
            mode = self._web_state.mode
            cmd  = self._web_state.pop_manual_cmd()
            if mode == "manual" and cmd:
                self._execute_manual(cmd)

        # ── 2. Obstacle check (always active) ────────────────────────────────
        dist = self._ultrasonic.distance_cm
        if dist < config.OBSTACLE_DIST_CM and mode == "auto":
            self._motor.stop()
            logger.debug("Obstacle at %.1f cm – motors stopped.", dist)

        # ── 3. Person detection ───────────────────────────────────────────────
        detections = self._detector.detect(frame)

        # ── 4. Intruder classification ────────────────────────────────────────
        intruder_det  = None
        intruder_conf = 0.0

        for det in detections:
            x1, y1, x2, y2 = det.crop_box
            # guard against empty or out-of-bounds crop
            y1c = max(0, y1); y2c = min(frame.shape[0], y2)
            x1c = max(0, x1); x2c = min(frame.shape[1], x2)
            if y2c <= y1c or x2c <= x1c:
                continue
            crop = frame[y1c:y2c, x1c:x2c]
            is_intruder, conf = self._classifier.classify(crop)
            if is_intruder and conf > intruder_conf:
                intruder_det  = det
                intruder_conf = conf

        # ── 5. Alert & tracking ───────────────────────────────────────────────
        if intruder_det is not None:
            if not self._intruder_active:
                self._intruder_active = True
                self._on_intruder_detected(frame, intruder_conf)

            if mode == "auto" and not self._ultrasonic.obstacle_detected:
                if not self._tracker.is_active:
                    self._tracker.start()
                self._tracker.update(intruder_det)
        else:
            if self._intruder_active:
                logger.info("Intruder left the frame.")
                self._intruder_active = False
                self._alert_sent      = False
            self._tracker.update(None)
            if mode == "auto" and not self._ultrasonic.obstacle_detected:
                # No intruder – idle
                if self._tracker.is_active and self._tracker.is_lost:
                    pass   # tracker handles search spin internally
                elif not self._tracker.is_active:
                    self._motor.stop()

        # ── 6. Annotate ───────────────────────────────────────────────────────
        self._update_fps()
        annotated = annotate_frame(
            frame        = frame,
            detections   = detections,
            intruder_detection  = intruder_det,
            intruder_confidence = intruder_conf,
            mode         = mode,
            obstacle_dist_cm = dist,
            fps          = self._fps,
        )
        if self._tracker.is_active:
            self._tracker.draw_overlay(annotated)

        # ── 7. Local window ───────────────────────────────────────────────────
        if self._show_window:
            cv2.imshow("Surveillance Robot", annotated)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                self._running = False

        # ── 8. Push to web UI ─────────────────────────────────────────────────
        if self._enable_web:
            jpg = encode_jpeg(annotated)
            self._web_state.update_frame(jpg)
            self._web_state.intruder_detected  = self._intruder_active
            self._web_state.intruder_confidence = intruder_conf
            self._web_state.tracking_active    = self._tracker.is_active
            self._web_state.obstacle_dist_cm   = dist
            self._web_state.motor_direction    = self._motor.current_direction
            self._web_state.fps                = self._fps

    # ── event handlers ────────────────────────────────────────────────────────

    def _on_intruder_detected(self, frame, confidence: float) -> None:
        logger.warning("INTRUDER DETECTED! Confidence=%.1f%%", confidence * 100)

        # Save snapshot
        ts   = time.strftime("%Y%m%d_%H%M%S")
        path = os.path.join(config.SNAPSHOT_DIR, f"intruder_{ts}.jpg")
        cv2.imwrite(path, frame)
        if self._enable_web:
            self._web_state.snapshot_path = path
        logger.info("Snapshot saved: %s", path)

        # Buzzer
        self._buzzer.alert()

        # Email (respects its own cooldown)
        if not self._alert_sent:
            self._emailer.send_alert(frame=frame, confidence=confidence)
            self._alert_sent = True

    # ── manual command dispatcher ─────────────────────────────────────────────

    def _execute_manual(self, cmd: str) -> None:
        dispatch = {
            "forward":  self._motor.forward,
            "backward": self._motor.backward,
            "left":     self._motor.turn_left,
            "right":    self._motor.turn_right,
            "stop":     self._motor.stop,
        }
        action = dispatch.get(cmd)
        if action:
            action()

    # ── FPS tracking ─────────────────────────────────────────────────────────

    def _update_fps(self) -> None:
        self._fps_n += 1
        now = time.time()
        elapsed = now - self._fps_t
        if elapsed >= 1.0:
            self._fps   = self._fps_n / elapsed
            self._fps_n = 0
            self._fps_t = now

    # ── shutdown ──────────────────────────────────────────────────────────────

    def _shutdown(self) -> None:
        logger.info("Shutting down…")
        self._tracker.stop()
        self._motor.cleanup()
        self._ultrasonic.stop()
        self._buzzer.cleanup()
        self._camera.stop()
        if self._show_window:
            cv2.destroyAllWindows()
        logger.info("Goodbye.")


# ── Entry point ───────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Autonomous Surveillance Robot")
    p.add_argument("--no-web", action="store_true",
                   help="Disable Flask web server (headless mode)")
    p.add_argument("--show",   action="store_true",
                   help="Show OpenCV window on local display")
    p.add_argument("--simulate", action="store_true",
                   help="Force simulation mode (no real GPIO)")
    return p.parse_args()


if __name__ == "__main__":
    args = parse_args()

    if args.simulate:
        os.environ["SIMULATE"] = "1"
        # Re-import config so the flag takes effect
        import importlib
        importlib.reload(config)

    pipeline = SurveillancePipeline(
        enable_web  = not args.no_web,
        show_window = args.show,
    )
    pipeline.run()
