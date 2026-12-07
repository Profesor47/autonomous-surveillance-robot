"""
Flask web application – live dashboard for the surveillance robot.

Endpoints
---------
GET  /                  → Main dashboard HTML
GET  /video_feed        → MJPEG live stream
GET  /api/status        → JSON system status
POST /api/control       → Manual motor command {"cmd": "forward"|"backward"|"left"|"right"|"stop"}
POST /api/mode          → Switch mode {"mode": "auto"|"manual"}
GET  /api/snapshot      → Latest JPEG snapshot download
"""

from __future__ import annotations
import json
import logging
import os
import time
from threading import Lock

import cv2
from flask import Flask, Response, jsonify, render_template, request, send_file

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import config

logger = logging.getLogger(__name__)

app = Flask(__name__, template_folder="templates", static_folder="static")
app.secret_key = config.SECRET_KEY

# ── Shared state (written by pipeline, read by Flask) ─────────────────────────

class _SharedState:
    def __init__(self):
        self._lock = Lock()
        self.frame_jpg: bytes | None        = None
        self.mode: str                      = "auto"       # "auto" | "manual"
        self.intruder_detected: bool        = False
        self.intruder_confidence: float     = 0.0
        self.tracking_active: bool          = False
        self.obstacle_dist_cm: float        = 999.0
        self.motor_direction: str           = "STOP"
        self.fps: float                     = 0.0
        self.classifier_loaded: bool        = False
        self.snapshot_path: str | None      = None
        self.uptime_start: float            = time.time()
        self._manual_cmd: str | None        = None

    # thread-safe setters / getters

    def update_frame(self, jpg: bytes) -> None:
        with self._lock:
            self.frame_jpg = jpg

    def get_frame(self) -> bytes | None:
        with self._lock:
            return self.frame_jpg

    def push_manual_cmd(self, cmd: str) -> None:
        with self._lock:
            self._manual_cmd = cmd

    def pop_manual_cmd(self) -> str | None:
        with self._lock:
            cmd = self._manual_cmd
            self._manual_cmd = None
            return cmd

    def to_dict(self) -> dict:
        with self._lock:
            return {
                "mode":               self.mode,
                "intruder_detected":  self.intruder_detected,
                "intruder_confidence": round(self.intruder_confidence * 100, 1),
                "tracking_active":    self.tracking_active,
                "obstacle_dist_cm":   round(self.obstacle_dist_cm, 1),
                "motor_direction":    self.motor_direction,
                "fps":                round(self.fps, 1),
                "classifier_loaded":  self.classifier_loaded,
                "uptime_s":           int(time.time() - self.uptime_start),
            }


# Singleton – imported and mutated by the main pipeline
state = _SharedState()


# ── MJPEG stream ──────────────────────────────────────────────────────────────

def _generate_stream():
    while True:
        jpg = state.get_frame()
        if jpg is None:
            time.sleep(0.05)
            continue
        yield (b"--frame\r\n"
               b"Content-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n")
        time.sleep(1 / config.FRAME_FPS)


@app.route("/video_feed")
def video_feed():
    return Response(_generate_stream(),
                    mimetype="multipart/x-mixed-replace; boundary=frame")


# ── Pages ─────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")


# ── API ───────────────────────────────────────────────────────────────────────

@app.route("/api/status")
def api_status():
    return jsonify(state.to_dict())


@app.route("/api/control", methods=["POST"])
def api_control():
    data = request.get_json(silent=True) or {}
    cmd  = str(data.get("cmd", "")).lower()
    valid = {"forward", "backward", "left", "right", "stop"}
    if cmd not in valid:
        return jsonify({"error": f"Invalid command. Choose from {valid}"}), 400
    state.push_manual_cmd(cmd)
    logger.info("Manual command queued: %s", cmd)
    return jsonify({"ok": True, "cmd": cmd})


@app.route("/api/mode", methods=["POST"])
def api_mode():
    data = request.get_json(silent=True) or {}
    mode = str(data.get("mode", "")).lower()
    if mode not in ("auto", "manual"):
        return jsonify({"error": "mode must be 'auto' or 'manual'"}), 400
    with state._lock:
        state.mode = mode
    logger.info("Mode switched to: %s", mode)
    return jsonify({"ok": True, "mode": mode})


@app.route("/api/snapshot")
def api_snapshot():
    path = state.snapshot_path
    if path and os.path.isfile(path):
        return send_file(path, mimetype="image/jpeg",
                         download_name="intruder_snapshot.jpg")
    return jsonify({"error": "No snapshot available"}), 404


def run_server(host: str = config.FLASK_HOST,
               port: int = config.FLASK_PORT,
               debug: bool = False) -> None:
    """Start Flask (blocking).  Call from a thread for background serving."""
    app.run(host=host, port=port, debug=debug, use_reloader=False, threaded=True)
