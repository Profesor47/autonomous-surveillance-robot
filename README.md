<h1 align="center">Autonomous Surveillance Robot</h1>

<p align="center">
  <b>A Raspberry Pi rover that detects people, classifies intruders, follows them and raises alerts</b>
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white">
  <img alt="PyTorch" src="https://img.shields.io/badge/PyTorch-CNN-EE4C2C?logo=pytorch&logoColor=white">
  <img alt="YOLOv8" src="https://img.shields.io/badge/YOLOv8-person%20detection-111F68">
  <img alt="OpenCV" src="https://img.shields.io/badge/OpenCV-4.x-5C3EE8?logo=opencv&logoColor=white">
  <img alt="Flask" src="https://img.shields.io/badge/Flask-dashboard-000000?logo=flask&logoColor=white">
  <img alt="Raspberry Pi" src="https://img.shields.io/badge/Raspberry%20Pi-GPIO-A22846?logo=raspberrypi&logoColor=white">
</p>

<p align="center">
  <a href="#how-it-works">How it works</a> ·
  <a href="#hardware">Hardware</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#web-dashboard">Dashboard</a> ·
  <a href="#project-structure">Structure</a>
</p>

---

This project was built for the *AI for Robotics* course of the M.Tech in Artificial Intelligence at Amrita Vishwa Vidyapeetham, Coimbatore. A single processing loop reads the camera, finds every person in the frame and passes each crop to a small CNN that decides whether the person is an intruder. When an intruder is confirmed, the robot sounds a buzzer, e-mails a snapshot with a link to the live stream and steers itself to keep the intruder centred, while an ultrasonic sensor stops it before a collision.

Every hardware call has a simulation path. With `SIMULATE=1` (the default) motor, buzzer and sensor commands are written to the log, so the complete pipeline runs on an ordinary laptop with a webcam.

## Highlights

| | |
|---|---|
| **Two-stage perception** | YOLOv8n finds people; a three-block CNN (64 × 64 input) classifies each crop as intruder or non-intruder |
| **Fallback detector** | if Ultralytics is unavailable, OpenCV's HOG people detector takes over without code changes |
| **Closed-loop tracking** | a proportional controller on the bounding-box centroid (gain `TRACK_KP`, dead band ±40 px) steers the rover |
| **Search behaviour** | when the target has been lost for 3 s, the rover spins slowly until it is found again |
| **Obstacle safety** | an HC-SR04 is polled in a background thread; the rover stops when an object is closer than 30 cm |
| **Rate-limited alerts** | the buzzer fires once per event, and the e-mail alert respects a cool-down window |
| **Live dashboard** | Flask serves an MJPEG stream, system status and a manual D-pad over HTTP |

## How it works

```mermaid
flowchart LR
    CAM[Camera<br/>640x480 @ 30 fps] --> DET[PersonDetector<br/>YOLOv8n / HOG]
    DET -->|person crops| CLS[IntruderClassifier<br/>3-block CNN]
    CLS -->|p >= 0.60| EVT{Intruder?}
    EVT -- yes --> BUZ[Buzzer]
    EVT -- yes --> MAIL[E-mail alert<br/>snapshot + stream link]
    EVT -- yes --> TRK[Centroid tracker<br/>P-control]
    TRK --> MOT[L298N motor driver]
    US[HC-SR04<br/>ultrasonic] -->|distance < 30 cm| MOT
    DET --> WEB[Flask dashboard<br/>MJPEG + REST]
    WEB -->|manual commands| MOT
```

1. **Detection.** `models/detector.py` runs YOLOv8n on each frame and keeps the COCO `person` class above a confidence of 0.50.
2. **Classification.** `models/intruder_classifier.py` resizes every person crop to 64 × 64 and applies a CNN of three Conv–BN–ReLU–MaxPool blocks (32, 64 and 128 filters) followed by a 256-unit dense layer. A softmax probability of 0.60 or more marks an intruder.
3. **Response.** `main.py` triggers the buzzer and the e-mail alert, stores a snapshot and starts the tracker.
4. **Tracking.** `robot/tracker.py` compares the centroid of the intruder's box with the frame centre and sends left, right or forward commands to `robot/controller.py`.
5. **Safety.** `robot/obstacle_avoidance.py` measures distance continuously, and the pipeline overrides any motion command when an obstacle is too close.

## Hardware

| Component | Connection (BCM numbering) |
|---|---|
| Raspberry Pi 4 with camera (USB or CSI) | `CAMERA_INDEX = 0` |
| L298N dual H-bridge, left motor | IN1 GPIO 17, IN2 GPIO 27, ENA GPIO 18 (PWM) |
| L298N dual H-bridge, right motor | IN3 GPIO 22, IN4 GPIO 23, ENB GPIO 24 (PWM) |
| HC-SR04 ultrasonic sensor | TRIG GPIO 5, ECHO GPIO 6 (through a voltage divider) |
| Buzzer | GPIO 25 |

All pins, thresholds and speeds are defined in [`config.py`](config.py).

## Quick start

```bash
git clone https://github.com/Profesor47/autonomous-surveillance-robot.git
cd autonomous-surveillance-robot
pip install -r requirements.txt

# Simulation on any PC with a webcam (default)
python main.py

# Headless, or with a local OpenCV window
python main.py --no-web
python main.py --show

# On the Raspberry Pi with real motors and sensors
SIMULATE=0 python main.py
```

The dashboard is then served at `http://<host>:5000`.

E-mail alerts read their settings from environment variables, so no credentials are stored in the code:

```bash
export ALERT_EMAIL_SENDER="sender@gmail.com"
export ALERT_EMAIL_PASSWORD="<gmail app password>"
export ALERT_EMAIL_RECIPIENT="you@example.com"
export LIVE_STREAM_URL="http://raspberrypi.local:5000"
```

> **Classifier weights.** Trained weights are not part of this repository. The classifier loads them from `models/intruder_cnn.pth`; when the file is missing, a warning is logged and every person is treated as a non-intruder, so detection, tracking and the dashboard can still be tested. Training images are expected in `data/intruder/` and `data/non_intruder/`.

## Web dashboard

| Endpoint | Method | Purpose |
|---|---|---|
| `/` | GET | dashboard page |
| `/video_feed` | GET | annotated MJPEG stream |
| `/api/status` | GET | mode, intruder flag, confidence, tracking state, obstacle distance, FPS, uptime |
| `/api/control` | POST | manual drive: `{"cmd": "forward" \| "backward" \| "left" \| "right" \| "stop"}` |
| `/api/mode` | POST | switch between `{"mode": "auto"}` and `{"mode": "manual"}` |
| `/api/snapshot` | GET | download the latest intruder snapshot |

The page shows the live feed with an intruder overlay, a status table, a confidence bar, an auto/manual switch and a D-pad for remote driving.

## Project structure

```
autonomous-surveillance-robot/
├── main.py                    # SurveillancePipeline: the main processing loop
├── config.py                  # camera, model, GPIO, alert and tracking settings
├── models/
│   ├── detector.py            # YOLOv8n person detector with HOG fallback
│   └── intruder_classifier.py # IntruderCNN and inference wrapper
├── robot/
│   ├── controller.py          # L298N motor control (GPIO or simulated)
│   ├── tracker.py             # centroid P-controller and search spin
│   └── obstacle_avoidance.py  # threaded HC-SR04 reader
├── alerts/
│   ├── buzzer.py              # GPIO buzzer patterns
│   └── email_alert.py         # HTML e-mail with snapshot (non-blocking)
├── utils/
│   ├── camera.py              # threaded frame grabber
│   └── frame_processor.py     # overlays and JPEG encoding
└── web/
    ├── app.py                 # Flask server and shared state
    ├── templates/index.html
    └── static/                # dashboard CSS and JavaScript
```

## Related work

[GUARDZILLA](https://github.com/Profesor47/guardzilla) is a companion project that uses face recognition (ArcFace embeddings) and a pan-tilt camera in place of a mobile base.

---

<p align="center"><sub>P M Arjun Krishna · M.Tech Artificial Intelligence · Amrita Vishwa Vidyapeetham</sub></p>
