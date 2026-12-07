"""
Intruder classifier – lightweight CNN trained on face/person crops.

Architecture
────────────
Input  : 64×64 RGB image
Block 1: Conv(32) → BN → ReLU → MaxPool
Block 2: Conv(64) → BN → ReLU → MaxPool
Block 3: Conv(128)→ BN → ReLU → MaxPool
Head   : Flatten → FC(256) → Dropout(0.4) → FC(2) → Softmax
Classes: 0 = non-intruder, 1 = intruder
"""

from __future__ import annotations
import logging
import os
from typing import Tuple

import cv2
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torchvision import transforms

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import config

logger = logging.getLogger(__name__)

# ── Model definition ──────────────────────────────────────────────────────────

class IntruderCNN(nn.Module):
    """Small CNN for binary intruder classification."""

    def __init__(self) -> None:
        super().__init__()
        self.features = nn.Sequential(
            # Block 1
            nn.Conv2d(3, 32, 3, padding=1),
            nn.BatchNorm2d(32),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(2, 2),          # 64→32

            # Block 2
            nn.Conv2d(32, 64, 3, padding=1),
            nn.BatchNorm2d(64),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(2, 2),          # 32→16

            # Block 3
            nn.Conv2d(64, 128, 3, padding=1),
            nn.BatchNorm2d(128),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(2, 2),          # 16→8
        )
        self.classifier = nn.Sequential(
            nn.Flatten(),
            nn.Linear(128 * 8 * 8, 256),
            nn.ReLU(inplace=True),
            nn.Dropout(0.4),
            nn.Linear(256, 2),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.classifier(self.features(x))


# ── Inference wrapper ─────────────────────────────────────────────────────────

_PREPROCESS = transforms.Compose([
    transforms.ToTensor(),
    transforms.Normalize(mean=[0.485, 0.456, 0.406],
                         std=[0.229, 0.224, 0.225]),
])


class IntruderClassifier:
    """
    Loads a trained IntruderCNN and classifies person crops.

    Parameters
    ----------
    model_path : str
        Path to the saved state-dict (.pth).  If absent, the classifier
        returns ``(False, 0.0)`` for every input (safe default).
    device : str
        ``"cpu"`` or ``"cuda"`` / ``"mps"``.
    """

    def __init__(self,
                 model_path: str = config.CLASSIFIER_MODEL,
                 device: str | None = None) -> None:
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.model: IntruderCNN | None = None
        self._load(model_path)

    # ── private ───────────────────────────────────────────────────────────────

    def _load(self, path: str) -> None:
        if not os.path.isfile(path):
            logger.warning(
                "Classifier weights not found at '%s'. "
                "Run train/train_classifier.py first. "
                "Defaulting to non-intruder for all persons.", path
            )
            return

        model = IntruderCNN().to(self.device)
        state = torch.load(path, map_location=self.device)
        model.load_state_dict(state)
        model.eval()
        self.model = model
        logger.info("Intruder classifier loaded from '%s' on %s", path, self.device)

    # ── public ────────────────────────────────────────────────────────────────

    def classify(self, crop_bgr: np.ndarray) -> Tuple[bool, float]:
        """
        Parameters
        ----------
        crop_bgr : ndarray  H×W×3 BGR image (person crop from detector)

        Returns
        -------
        (is_intruder, confidence)
        """
        if self.model is None:
            return False, 0.0

        h, w = config.CLASSIFIER_INPUT_SZ
        rgb = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2RGB)
        rgb = cv2.resize(rgb, (w, h))

        tensor = _PREPROCESS(rgb).unsqueeze(0).to(self.device)

        with torch.no_grad():
            logits = self.model(tensor)
            probs  = F.softmax(logits, dim=1)[0]

        intruder_prob = float(probs[1])
        is_intruder   = intruder_prob >= config.INTRUDER_THRESHOLD
        return is_intruder, intruder_prob

    def is_model_loaded(self) -> bool:
        return self.model is not None
