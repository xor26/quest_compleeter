"""YOLO nameplate detector.

Active via ``perception.detector: yolo`` in ``configs/settings.yaml``; the model
checkpoint defaults to ``best.pt`` at the project root (trained on the corpus
gathered by ``tools/collect_data.py`` and labeled into ``frames/labeled/``).

``perception.yolo.model_path`` may also point at a model exported by
``tools/export_model.py`` (``.onnx``, or an ``*_openvino_model`` directory);
those run through ``perception.runtime`` without torch, with an exact thread
budget and a rectangular input.

The model is single-class (``nameplate``): it localizes plates only. Reaction,
name, and level are assigned afterwards by ``perception.classify`` (bar hue +
OCR), so detections leave this module with ``reaction="unknown"`` until then.

After each ``detect()`` call, ``last_timings`` holds the
``preprocess`` / ``infer`` / ``postprocess`` split in milliseconds for the
loop's per-stage metrics.
"""

from __future__ import annotations

import logging
import time

import numpy as np

from ..config import YoloConfig
from . import runtime
from .types import Target

log = logging.getLogger(__name__)


def _to_numpy(values: object) -> np.ndarray:
    """Ultralytics boxes are torch tensors; tests may hand us plain arrays."""
    if hasattr(values, "cpu"):
        values = values.cpu()
    if hasattr(values, "numpy"):
        values = values.numpy()
    return np.asarray(values)


def to_bgr(frame: np.ndarray) -> np.ndarray:
    """Contiguous 3-channel BGR. Capture yields BGRA; a ``[:, :, :3]`` view
    would be strided and force every consumer into a slow copy."""
    if frame.ndim == 3 and frame.shape[2] == 4:
        import cv2  # lazy

        return cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
    return frame


class YoloDetector:
    def __init__(self, cfg: YoloConfig) -> None:
        self.cfg = cfg
        self._model = None  # ultralytics YOLO, for .pt checkpoints
        self._runner: runtime.Runner | None = None  # exported models
        self.last_timings: dict[str, float] = {}

    # --- loading ---------------------------------------------------------

    def _load(self) -> None:
        if self._model is not None or self._runner is not None:
            return
        if runtime.is_exported(self.cfg.model_path):
            runner = runtime.load_runner(self.cfg.model_path, self.cfg.threads, self.cfg.device)
            self._check_size(runner)
            self._runner = runner
            log.info(
                "YOLO: exported model %s (input %s, threads=%s)",
                self.cfg.model_path,
                runner.fixed_size or "dynamic",
                self.cfg.threads,
            )
            return
        if self.cfg.threads:
            import torch  # lazy: only the .pt path needs it

            torch.set_num_threads(self.cfg.threads)
        from ultralytics import YOLO  # lazy import

        self._model = YOLO(self.cfg.model_path)

    def _check_size(self, runner: runtime.Runner) -> None:
        """A static-shape model only runs at its own size: fail at start-up."""
        fixed = runner.fixed_size
        if fixed is None:
            return
        configured = self.cfg.imgsz
        if isinstance(configured, int) or tuple(configured) != tuple(fixed):
            raise ValueError(
                f"model {self.cfg.model_path} has a fixed input of {list(fixed)} (h, w) "
                f"but perception.yolo.imgsz is {configured!r}; "
                f"set perception.yolo.imgsz: {list(fixed)}"
            )

    # --- inference -------------------------------------------------------

    def detect(self, frame: np.ndarray, timestamp: float) -> list[Target]:
        self._load()
        t0 = time.perf_counter()
        image = to_bgr(frame)
        convert_ms = (time.perf_counter() - t0) * 1000.0
        if self._runner is not None:
            xyxy, confs = self._detect_exported(image, convert_ms)
        else:
            xyxy, confs = self._detect_ultralytics(image, convert_ms)
        return [
            Target(
                bbox=(round(x1), round(y1), round(x2 - x1), round(y2 - y1)),
                confidence=float(conf),
                timestamp=timestamp,
            )
            for (x1, y1, x2, y2), conf in zip(xyxy, confs)
        ]

    def _detect_exported(
        self, image: np.ndarray, convert_ms: float
    ) -> tuple[np.ndarray, np.ndarray]:
        assert self._runner is not None
        frame_hw = image.shape[:2]
        t0 = time.perf_counter()
        size = runtime.input_size(self.cfg.imgsz, frame_hw)
        blob, box = runtime.letterbox(image, size)
        t1 = time.perf_counter()
        output = self._runner.run(blob)
        t2 = time.perf_counter()
        xyxy, confs = runtime.decode(
            output, box, frame_hw, self.cfg.confidence, end2end=self._runner.end2end
        )
        t3 = time.perf_counter()
        self.last_timings = {
            "preprocess": convert_ms + (t1 - t0) * 1000.0,
            "infer": (t2 - t1) * 1000.0,
            "postprocess": (t3 - t2) * 1000.0,
        }
        return xyxy, confs

    def _detect_ultralytics(
        self, image: np.ndarray, convert_ms: float
    ) -> tuple[np.ndarray, np.ndarray]:
        imgsz = self.cfg.imgsz if isinstance(self.cfg.imgsz, int) else list(self.cfg.imgsz)
        t0 = time.perf_counter()
        results = self._model.predict(
            image,
            conf=self.cfg.confidence,
            device=self.cfg.device,
            imgsz=imgsz,
            verbose=False,
        )
        total_ms = (time.perf_counter() - t0) * 1000.0
        boxes_out: list[np.ndarray] = []
        confs_out: list[np.ndarray] = []
        speed: dict[str, float] = {}
        for result in results:
            speed = getattr(result, "speed", None) or speed
            boxes = result.boxes
            if boxes is None:
                continue
            boxes_out.append(_to_numpy(boxes.xyxy).reshape(-1, 4))
            confs_out.append(_to_numpy(boxes.conf).reshape(-1))
        if speed:
            self.last_timings = {
                "preprocess": convert_ms + float(speed.get("preprocess", 0.0)),
                "infer": float(speed.get("inference", 0.0)),
                "postprocess": float(speed.get("postprocess", 0.0)),
            }
        else:
            self.last_timings = {"preprocess": convert_ms, "infer": total_ms}
        if not boxes_out:
            return np.zeros((0, 4)), np.zeros(0)
        return np.concatenate(boxes_out), np.concatenate(confs_out)
