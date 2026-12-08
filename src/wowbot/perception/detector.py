"""Detector interface and factory.

Everything downstream depends only on ``Detector.detect`` so the classical
nameplate detector and the YOLO model are interchangeable.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

import numpy as np

from ..config import PerceptionConfig
from .types import Target


class Detector(Protocol):
    def detect(self, frame: np.ndarray, timestamp: float) -> Sequence[Target]:
        """Return detected targets for a single frame."""
        ...


def make_detector(cfg: PerceptionConfig) -> Detector:
    if cfg.detector == "nameplates":
        from .nameplates import NameplateDetector

        return NameplateDetector(cfg.nameplates)
    if cfg.detector == "yolo":
        from .yolo import YoloDetector

        return YoloDetector(cfg.yolo)
    raise ValueError(f"unknown detector: {cfg.detector!r}")
