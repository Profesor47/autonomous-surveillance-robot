"""
Obstacle avoidance using an HC-SR04 ultrasonic sensor.

The sensor is read in a background thread so the main pipeline never
blocks on the ~20 ms measurement pulse.

Wiring
------
    TRIG → config.ULTRASONIC_TRIG  (BCM GPIO)
    ECHO → config.ULTRASONIC_ECHO  (BCM GPIO, through a voltage-divider if 5 V sensor)
"""

from __future__ import annotations
import logging
import threading
import time
from typing import Optional

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import config

logger = logging.getLogger(__name__)

_SPEED_OF_SOUND_CM_US = 0.0343    # cm per microsecond at ~20 °C
_MEASURE_INTERVAL     = 0.1       # seconds between measurements
_TIMEOUT_S            = 0.04      # 40 ms → max range ≈ 680 cm


# ── GPIO shim (simulation) ────────────────────────────────────────────────────

class _SimGPIO:
    BCM = OUT = IN = HIGH = LOW = 0
    RISING = FALLING = BOTH = 0

    def setmode(self, *a): pass
    def setwarnings(self, *a): pass
    def setup(self, *a, **kw): pass
    def output(self, pin, val): pass
    def input(self, pin): return 0
    def cleanup(self): pass

    # time helpers still needed
    @staticmethod
    def fake_pulse(*a, **kw): return 0.0006   # 10 cm simulated distance


def _get_gpio():
    if config.SIMULATE:
        return _SimGPIO()
    try:
        import RPi.GPIO as GPIO
        return GPIO
    except ImportError:
        logger.warning("RPi.GPIO not found – using ultrasonic simulation.")
        return _SimGPIO()


# ── Sensor class ──────────────────────────────────────────────────────────────

class UltrasonicSensor:
    """
    Background thread that continuously reads distance from an HC-SR04.

    Usage
    -----
    sensor = UltrasonicSensor()
    sensor.start()
    ...
    dist = sensor.distance_cm   # latest reading
    if sensor.obstacle_detected:
        robot.stop()
    sensor.stop()
    """

    def __init__(self) -> None:
        self._gpio = _get_gpio()
        self._distance: float = 999.0    # last measured distance in cm
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._setup()

    def _setup(self) -> None:
        GPIO = self._gpio
        GPIO.setmode(GPIO.BCM)
        GPIO.setwarnings(False)
        GPIO.setup(config.ULTRASONIC_TRIG, GPIO.OUT)
        GPIO.setup(config.ULTRASONIC_ECHO, GPIO.IN)
        GPIO.output(config.ULTRASONIC_TRIG, GPIO.LOW)
        time.sleep(0.05)   # let sensor settle

    def _measure_once(self) -> float:
        """Return distance in centimetres (or 999 on timeout)."""
        GPIO = self._gpio
        if config.SIMULATE:
            # Return a safe distance by default; you can mock this in tests
            return 100.0

        # Send 10 µs pulse
        GPIO.output(config.ULTRASONIC_TRIG, GPIO.HIGH)
        time.sleep(0.00001)
        GPIO.output(config.ULTRASONIC_TRIG, GPIO.LOW)

        # Wait for echo start
        t_start = time.time()
        while GPIO.input(config.ULTRASONIC_ECHO) == 0:
            if time.time() - t_start > _TIMEOUT_S:
                return 999.0

        pulse_start = time.time()

        # Wait for echo end
        while GPIO.input(config.ULTRASONIC_ECHO) == 1:
            if time.time() - pulse_start > _TIMEOUT_S:
                return 999.0

        pulse_end = time.time()
        duration_us = (pulse_end - pulse_start) * 1_000_000
        distance = duration_us * _SPEED_OF_SOUND_CM_US / 2.0
        return round(distance, 1)

    def _loop(self) -> None:
        while self._running:
            try:
                self._distance = self._measure_once()
            except Exception as exc:
                logger.warning("Ultrasonic read error: %s", exc)
            time.sleep(_MEASURE_INTERVAL)

    # ── control ───────────────────────────────────────────────────────────────

    def start(self) -> None:
        self._running = True
        self._thread  = threading.Thread(target=self._loop, daemon=True, name="ultrasonic")
        self._thread.start()
        logger.info("UltrasonicSensor thread started (simulate=%s)", config.SIMULATE)

    def stop(self) -> None:
        self._running = False
        if self._thread:
            self._thread.join(timeout=1.0)
        self._gpio.cleanup()

    # ── properties ────────────────────────────────────────────────────────────

    @property
    def distance_cm(self) -> float:
        return self._distance

    @property
    def obstacle_detected(self) -> bool:
        return self._distance < config.OBSTACLE_DIST_CM
