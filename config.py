"""
Central configuration for the Autonomous Robotic Surveillance System.
Edit these values to match your hardware and environment.
"""

import os

# ── Camera ────────────────────────────────────────────────────────────────────
CAMERA_INDEX        = 0          # 0 = default webcam
FRAME_WIDTH         = 640
FRAME_HEIGHT        = 480
FRAME_FPS           = 30

# ── YOLO Detection ────────────────────────────────────────────────────────────
YOLO_MODEL          = "yolov8n.pt"          # nano – fast on Pi
YOLO_CONFIDENCE     = 0.50                  # minimum detection confidence
PERSON_CLASS_ID     = 0                     # COCO class index for "person"

# ── Intruder Classifier ───────────────────────────────────────────────────────
CLASSIFIER_MODEL    = "models/intruder_cnn.pth"
CLASSIFIER_INPUT_SZ = (64, 64)              # H × W expected by the CNN
INTRUDER_THRESHOLD  = 0.60                  # probability above which → intruder

# ── Robot Motor Pins (BCM numbering, Raspberry Pi GPIO) ───────────────────────
MOTOR_LEFT_FWD      = 17
MOTOR_LEFT_BWD      = 27
MOTOR_LEFT_PWM      = 18   # ENA
MOTOR_RIGHT_FWD     = 22
MOTOR_RIGHT_BWD     = 23
MOTOR_RIGHT_PWM     = 24   # ENB
MOTOR_SPEED         = 60   # PWM duty cycle 0-100

# ── Ultrasonic Sensor ─────────────────────────────────────────────────────────
ULTRASONIC_TRIG     = 5
ULTRASONIC_ECHO     = 6
OBSTACLE_DIST_CM    = 30   # stop / avoid if closer than this

# ── Buzzer ────────────────────────────────────────────────────────────────────
BUZZER_PIN          = 25
BUZZER_BEEPS        = 3
BUZZER_BEEP_DUR     = 0.3  # seconds

# ── Email Alert ───────────────────────────────────────────────────────────────
EMAIL_SENDER        = os.getenv("ALERT_EMAIL_SENDER", "your_sender@gmail.com")
EMAIL_PASSWORD      = os.getenv("ALERT_EMAIL_PASSWORD", "your_app_password")
EMAIL_RECIPIENT     = os.getenv("ALERT_EMAIL_RECIPIENT", "your_alert@email.com")
EMAIL_SMTP_HOST     = "smtp.gmail.com"
EMAIL_SMTP_PORT     = 587
# Public URL that recipients can click to open the live dashboard.
# Set this env-var to your Pi's IP or a tunnelled URL (e.g. ngrok).
LIVE_STREAM_URL     = os.getenv("LIVE_STREAM_URL", "http://raspberrypi.local:5000")

# ── Flask Web UI ──────────────────────────────────────────────────────────────
FLASK_HOST          = "0.0.0.0"
FLASK_PORT          = 5000
FLASK_DEBUG         = False
SECRET_KEY          = os.getenv("FLASK_SECRET", "change-me-in-production")

# ── Tracking ──────────────────────────────────────────────────────────────────
# Proportional gain for centroid-based steering correction
TRACK_KP            = 0.15
# Dead-band: if centroid is within ±CENTRE_DEAD_BAND px of frame centre, go straight
CENTRE_DEAD_BAND    = 40

# ── Paths ─────────────────────────────────────────────────────────────────────
BASE_DIR            = os.path.dirname(os.path.abspath(__file__))
SNAPSHOT_DIR        = os.path.join(BASE_DIR, "snapshots")
os.makedirs(SNAPSHOT_DIR, exist_ok=True)

# ── Simulation mode (True = no GPIO, no real motors – run on any PC) ──────────
SIMULATE            = os.getenv("SIMULATE", "1") == "1"
