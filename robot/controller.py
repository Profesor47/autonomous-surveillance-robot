"""
L298N motor-driver controller.

In SIMULATE mode (config.SIMULATE = True) all GPIO calls are replaced by
console log messages so the code runs on any PC without hardware attached.
"""

from __future__ import annotations
import logging
import time
from enum import Enum, auto

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import config

logger = logging.getLogger(__name__)


class Direction(Enum):
    FORWARD  = auto()
    BACKWARD = auto()
    LEFT     = auto()
    RIGHT    = auto()
    STOP     = auto()


# ── GPIO shim (simulation) ────────────────────────────────────────────────────

class _SimGPIO:
    BCM = OUT = IN = HIGH = LOW = 0

    def setmode(self, *a): pass
    def setwarnings(self, *a): pass
    def setup(self, *a, **kw): pass
    def output(self, pin, val): logger.debug("SIM GPIO %s → %s", pin, val)
    def cleanup(self): logger.debug("SIM GPIO cleanup")

    class PWM:
        def __init__(self, pin, freq): self._pin = pin
        def start(self, dc): logger.debug("SIM PWM pin=%s start dc=%s", self._pin, dc)
        def ChangeDutyCycle(self, dc): pass
        def stop(self): pass


def _get_gpio():
    if config.SIMULATE:
        return _SimGPIO()
    try:
        import RPi.GPIO as GPIO
        return GPIO
    except ImportError:
        logger.warning("RPi.GPIO not found – switching to simulation mode.")
        return _SimGPIO()


# ── Motor controller ──────────────────────────────────────────────────────────

class MotorController:
    """
    Controls two DC motors through an L298N driver board.

    Pin mapping (BCM):
        Left  : FWD=MOTOR_LEFT_FWD  BWD=MOTOR_LEFT_BWD   PWM=MOTOR_LEFT_PWM
        Right : FWD=MOTOR_RIGHT_FWD BWD=MOTOR_RIGHT_BWD  PWM=MOTOR_RIGHT_PWM
    """

    def __init__(self) -> None:
        self._gpio = _get_gpio()
        self._speed = config.MOTOR_SPEED
        self._current_dir = Direction.STOP
        self._setup()

    # ── setup ─────────────────────────────────────────────────────────────────

    def _setup(self) -> None:
        GPIO = self._gpio
        GPIO.setmode(GPIO.BCM)
        GPIO.setwarnings(False)

        pins = [
            config.MOTOR_LEFT_FWD, config.MOTOR_LEFT_BWD, config.MOTOR_LEFT_PWM,
            config.MOTOR_RIGHT_FWD, config.MOTOR_RIGHT_BWD, config.MOTOR_RIGHT_PWM,
        ]
        for p in pins:
            GPIO.setup(p, GPIO.OUT)

        self._pwm_left  = GPIO.PWM(config.MOTOR_LEFT_PWM,  1000)
        self._pwm_right = GPIO.PWM(config.MOTOR_RIGHT_PWM, 1000)
        self._pwm_left.start(0)
        self._pwm_right.start(0)
        logger.info("MotorController initialised (simulate=%s)", config.SIMULATE)

    # ── low-level helpers ─────────────────────────────────────────────────────

    def _set_left(self, fwd: bool, bwd: bool, speed: int) -> None:
        GPIO = self._gpio
        GPIO.output(config.MOTOR_LEFT_FWD, GPIO.HIGH if fwd else GPIO.LOW)
        GPIO.output(config.MOTOR_LEFT_BWD, GPIO.HIGH if bwd else GPIO.LOW)
        self._pwm_left.ChangeDutyCycle(speed)

    def _set_right(self, fwd: bool, bwd: bool, speed: int) -> None:
        GPIO = self._gpio
        GPIO.output(config.MOTOR_RIGHT_FWD, GPIO.HIGH if fwd else GPIO.LOW)
        GPIO.output(config.MOTOR_RIGHT_BWD, GPIO.HIGH if bwd else GPIO.LOW)
        self._pwm_right.ChangeDutyCycle(speed)

    # ── public movement API ───────────────────────────────────────────────────

    def forward(self, speed: int | None = None) -> None:
        s = speed or self._speed
        self._set_left(True, False, s)
        self._set_right(True, False, s)
        self._current_dir = Direction.FORWARD
        logger.debug("FORWARD  speed=%s", s)

    def backward(self, speed: int | None = None) -> None:
        s = speed or self._speed
        self._set_left(False, True, s)
        self._set_right(False, True, s)
        self._current_dir = Direction.BACKWARD
        logger.debug("BACKWARD speed=%s", s)

    def turn_left(self, speed: int | None = None) -> None:
        s = speed or self._speed
        self._set_left(False, True, s)    # left motor reverse
        self._set_right(True, False, s)   # right motor forward
        self._current_dir = Direction.LEFT
        logger.debug("LEFT     speed=%s", s)

    def turn_right(self, speed: int | None = None) -> None:
        s = speed or self._speed
        self._set_left(True, False, s)    # left forward
        self._set_right(False, True, s)   # right reverse
        self._current_dir = Direction.RIGHT
        logger.debug("RIGHT    speed=%s", s)

    def stop(self) -> None:
        self._set_left(False, False, 0)
        self._set_right(False, False, 0)
        self._current_dir = Direction.STOP
        logger.debug("STOP")

    def steer(self, error: float) -> None:
        """
        Proportional steering for centroid tracking.

        Parameters
        ----------
        error : float
            Signed horizontal offset of target centroid from frame centre.
            Negative → target is to the left  → turn left.
            Positive → target is to the right → turn right.
        """
        correction = int(abs(error) * config.TRACK_KP)

        if abs(error) < config.CENTRE_DEAD_BAND:
            self.forward()
        elif error < 0:
            # turn left: slow down left wheel
            self._set_left(True, False, max(0, self._speed - correction))
            self._set_right(True, False, self._speed)
            self._current_dir = Direction.FORWARD
        else:
            # turn right: slow down right wheel
            self._set_left(True, False, self._speed)
            self._set_right(True, False, max(0, self._speed - correction))
            self._current_dir = Direction.FORWARD

    def set_speed(self, speed: int) -> None:
        self._speed = max(0, min(100, speed))

    @property
    def current_direction(self) -> str:
        return self._current_dir.name

    def cleanup(self) -> None:
        self.stop()
        self._pwm_left.stop()
        self._pwm_right.stop()
        self._gpio.cleanup()
