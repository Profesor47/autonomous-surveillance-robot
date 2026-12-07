"""
Email alert module.

Sends an HTML email with:
  • An embedded snapshot of the intruder (PNG attachment)
  • A clickable link to the live monitoring dashboard

Uses Gmail SMTP with App Password by default.
Sending is non-blocking (daemon thread).
"""

from __future__ import annotations
import logging
import smtplib
import threading
import time
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional

import cv2
import numpy as np

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import config

logger = logging.getLogger(__name__)

_COOLDOWN_SECONDS = 60   # minimum seconds between successive alert emails


class EmailAlerter:
    """
    Sends intruder-alert emails asynchronously.

    Parameters
    ----------
    sender    : str  Gmail (or other SMTP) address.
    password  : str  App password (not account password).
    recipient : str  Address that receives alerts.
    """

    def __init__(self,
                 sender:    str = config.EMAIL_SENDER,
                 password:  str = config.EMAIL_PASSWORD,
                 recipient: str = config.EMAIL_RECIPIENT) -> None:
        self._sender    = sender
        self._password  = password
        self._recipient = recipient
        self._last_sent: float = 0.0
        self._lock = threading.Lock()

    # ── public ────────────────────────────────────────────────────────────────

    def send_alert(self, frame: Optional[np.ndarray] = None,
                   confidence: float = 0.0) -> None:
        """
        Dispatch alert email in a background thread.

        Parameters
        ----------
        frame      : BGR ndarray  Snapshot frame (will be JPEG-encoded).
        confidence : float        Classifier confidence for the intruder label.
        """
        with self._lock:
            now = time.time()
            if now - self._last_sent < _COOLDOWN_SECONDS:
                remaining = int(_COOLDOWN_SECONDS - (now - self._last_sent))
                logger.debug("Email cooldown active – %d s remaining.", remaining)
                return
            self._last_sent = now

        # Encode snapshot
        img_bytes: Optional[bytes] = None
        if frame is not None:
            ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if ok:
                img_bytes = buf.tobytes()

        t = threading.Thread(
            target=self._send,
            args=(img_bytes, confidence),
            daemon=True,
            name="email-alert",
        )
        t.start()

    # ── private ───────────────────────────────────────────────────────────────

    def _build_message(self,
                       img_bytes: Optional[bytes],
                       confidence: float) -> MIMEMultipart:
        msg = MIMEMultipart("related")
        msg["Subject"] = "⚠ INTRUDER DETECTED – Surveillance Alert"
        msg["From"]    = self._sender
        msg["To"]      = self._recipient

        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        live_url  = config.LIVE_STREAM_URL

        html_body = f"""
        <html><body style="font-family:Arial,sans-serif;">
          <h2 style="color:#cc0000;">⚠ Intruder Detected!</h2>
          <table>
            <tr><td><b>Time</b></td><td>{timestamp}</td></tr>
            <tr><td><b>Confidence</b></td><td>{confidence*100:.1f}%</td></tr>
            <tr><td><b>Live Feed</b></td>
                <td><a href="{live_url}">{live_url}</a></td></tr>
          </table>
          {"<br><img src='cid:snapshot' style='max-width:480px;border:2px solid #cc0000;'>"
           if img_bytes else ""}
          <p style="color:#888;font-size:12px;">
            Autonomous Robotic Surveillance System — AI for Robotics Project
          </p>
        </body></html>
        """

        alt = MIMEMultipart("alternative")
        alt.attach(MIMEText("Intruder detected! Open the live feed: " + live_url, "plain"))
        alt.attach(MIMEText(html_body, "html"))
        msg.attach(alt)

        if img_bytes:
            img_part = MIMEImage(img_bytes, _subtype="jpeg")
            img_part.add_header("Content-ID", "<snapshot>")
            img_part.add_header("Content-Disposition", "inline",
                                filename="intruder_snapshot.jpg")
            msg.attach(img_part)

        return msg

    def _send(self, img_bytes: Optional[bytes], confidence: float) -> None:
        try:
            msg = self._build_message(img_bytes, confidence)
            with smtplib.SMTP(config.EMAIL_SMTP_HOST, config.EMAIL_SMTP_PORT,
                              timeout=15) as server:
                server.ehlo()
                server.starttls()
                server.login(self._sender, self._password)
                server.sendmail(self._sender, self._recipient, msg.as_string())
            logger.info("Alert email sent to %s", self._recipient)
        except Exception as exc:
            logger.error("Failed to send alert email: %s", exc)
