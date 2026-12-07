"""
Buzzer alert module.

Drives a passive or active buzzer connected to a GPIO pin.
In simulation mode, a console message is printed instead.
"""

from __future__ import annotations
import logging
import threading
import time

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import config

logger = logging.getLogger(__name__)


def _get_gpio():
    if config.SIMULATE:
        class _Sim:
            BCM = OUT = HIGH = LOW = 0
            def setmode(self, *a): pass
            def setwarnings(self, *a): pass
            def setup(self, *a, **kw): pass
            def output(self, pin, val):
                logger.info("SIM BUZZER pin=%s val=%s", pin, val)
            def cleanup(self): pass
        return _Sim()
    try:
        import RPi.GPIO as GPIO
        return GPIO
    except ImportError:
        logger.warning("RPi.GPIO not found – buzzer in simulation mode.")

        class _Sim:
            BCM = OUT = HIGH = LOW = 0
            def setmode(self, *a): pass
            def setwarnings(self, *a): pass
            def setup(self, *a, **kw): pass
            def output(self, pin, val):
                logger.info("SIM BUZZER pin=%s val=%s", pin, val)
            def cleanup(self): pass
        return _Sim()


class Buzzer:
    """
    Non-blocking buzzer that beeps in a daemon thread.

    Usage
    -----
    buzzer = Buzzer()
    buzzer.alert()          # beeps config.BUZZER_BEEPS times asynchronously
    buzzer.continuous()     # stays ON until buzzer.off() is called
    buzzer.off()
    """

    def __init__(self) -> None:
        self._gpio = _get_gpio()
        self._pin  = config.BUZZER_PIN
        self._lock = threading.Lock()
        self._active_thread: threading.Thread | None = None
        self._stop_flag = threading.Event()

        GPIO = self._gpio
        GPIO.setmode(GPIO.BCM)
        GPIO.setwarnings(False)
        GPIO.setup(self._pin, GPIO.OUT)
        GPIO.output(self._pin, GPIO.LOW)
        logger.info("Buzzer initialised on pin %s (simulate=%s)",
                    self._pin, config.SIMULATE)

    # ── private ───────────────────────────────────────────────────────────────

    def _beep_loop(self, times: int, duration: float) -> None:
        GPIO = self._gpio
        for _ in range(times):
            if self._stop_flag.is_set():
                break
            GPIO.output(self._pin, GPIO.HIGH)
            time.sleep(duration)
            GPIO.output(self._pin, GPIO.LOW)
            time.sleep(duration * 0.5)
        GPIO.output(self._pin, GPIO.LOW)

    def _continuous_loop(self) -> None:
        self._gpio.output(self._pin, self._gpio.HIGH)
        self._stop_flag.wait()
        self._gpio.output(self._pin, self._gpio.LOW)

    def _start_thread(self, target, *args) -> None:
        with self._lock:
            # Cancel any running beep
            if self._active_thread and self._active_thread.is_alive():
                self._stop_flag.set()
                self._active_thread.join(timeout=2.0)
            self._stop_flag.clear()
            self._active_thread = threading.Thread(
                target=target, args=args, daemon=True, name="buzzer")
            self._active_thread.start()

    # ── public ────────────────────────────────────────────────────────────────

    def alert(self,
              times: int | None    = None,
              duration: float | None = None) -> None:
        """Beep *times* × *duration* seconds asynchronously."""
        n = times    or config.BUZZER_BEEPS
        d = duration or config.BUZZER_BEEP_DUR
        logger.info("Buzzer alert: %d beeps × %.1f s", n, d)
        self._start_thread(self._beep_loop, n, d)

    def continuous(self) -> None:
        """Turn buzzer on until off() is called."""
        logger.info("Buzzer ON (continuous)")
        self._start_thread(self._continuous_loop)

    def off(self) -> None:
        """Turn buzzer off immediately."""
        self._stop_flag.set()
        self._gpio.output(self._pin, self._gpio.LOW)
        logger.info("Buzzer OFF")

    def cleanup(self) -> None:
        self.off()
        self._gpio.cleanup()
