"""YOLO nameplate detector.

Active via ``perception.detector: yolo`` in ``configs/settings.yaml``; the model
checkpoint defaults to ``best.pt`` at the project root (trained on the corpus
gathered by ``tools/collect_data.py`` and labeled into ``frames/labeled/``).

The model is single-class (``nameplate``): it localizes plates only. Reaction,
name, and level are assigned afterwards by ``perception.classify`` (bar hue +
OCR), so detections leave this module with ``reaction="unknown"`` until then.
"""

from __future__ import annotations

import numpy as np

from ..config import YoloConfig
from .types import Target


def _to_numpy(values: object) -> np.ndarray:
    """Ultralytics boxes are torch tensors; tests may hand us plain arrays."""
    if hasattr(values, "cpu"):
        values = values.cpu()
    if hasattr(values, "numpy"):
        values = values.numpy()
    return np.asarray(values)


class YoloDetector:
    def __init__(self, cfg: YoloConfig) -> None:
        self.cfg = cfg
        self._model = None

    def _load(self) -> None:
        if self._model is None:
            from ultralytics import YOLO  # lazy import

            self._model = YOLO(self.cfg.model_path)

    def detect(self, frame: np.ndarray, timestamp: float) -> list[Target]:
        self._load()
        # Capture yields BGRA; ultralytics expects 3 channels.
        image = frame[:, :, :3] if frame.ndim == 3 and frame.shape[2] == 4 else frame
        results = self._model.predict(
            image,
            conf=self.cfg.confidence,
            device=self.cfg.device,
            imgsz=self.cfg.imgsz,
            verbose=False,
        )
        targets: list[Target] = []
        for result in results:
            boxes = result.boxes
            if boxes is None:
                continue
            for (x1, y1, x2, y2), conf in zip(_to_numpy(boxes.xyxy), _to_numpy(boxes.conf)):
                targets.append(
                    Target(
                        bbox=(round(x1), round(y1), round(x2 - x1), round(y2 - y1)),
                        confidence=float(conf),
                        timestamp=timestamp,
                    )
                )
        return targets
