"""Inference runtimes for exported YOLO models (ONNX Runtime, OpenVINO).

The PyTorch checkpoint (``best.pt``) runs through ultralytics. Models exported
by ``tools/export_model.py`` run here instead, without importing torch or
ultralytics, so that:

* the compute thread count is set exactly (``perception.yolo.threads``) - the
  game, the detector and OCR share the CPU, and a runtime that spawns one
  thread per core oversubscribes it;
* the input is a rectangle matching the capture aspect (3440x1440 at width
  960 -> 960x416, 43 % of the pixels of a 960x960 square);
* per-call overhead is just letterbox + one session run + NMS.

Pre/postprocessing mirror ultralytics' predict path: letterbox with grey (114)
padding split evenly between both sides, RGB, 0..1 float CHW; the raw output
is ``(1, 4 + nc, N)`` with ``cx, cy, w, h`` in input pixels followed by class
scores (YOLOv8/YOLO11 heads), or ``(1, N, 6)`` ``x1, y1, x2, y2, score, cls``
for end-to-end (NMS-free) heads.
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

STRIDE = 32
IOU_THRESHOLD = 0.7  # ultralytics' predict default
MAX_DET = 300
PAD_VALUE = 114


def is_exported(path: str | Path) -> bool:
    """True for an ONNX file or an OpenVINO model (``.xml`` or its export dir)."""
    p = Path(path)
    return p.suffix == ".onnx" or p.suffix == ".xml" or p.name.endswith("_openvino_model")


def input_size(
    imgsz: int | tuple[int, int], frame_hw: tuple[int, int], stride: int = STRIDE
) -> tuple[int, int]:
    """Model input ``(h, w)`` for a frame.

    ``[h, w]`` is used as given. An int is the size of the frame's *long* side
    (as in ultralytics); the short side follows the aspect ratio, rounded up to
    the stride - the same rectangle ultralytics' own predict letterboxes to.
    """
    if not isinstance(imgsz, int):
        return int(imgsz[0]), int(imgsz[1])
    fh, fw = frame_hw
    scale = imgsz / max(fh, fw)
    h = math.ceil(fh * scale / stride) * stride
    w = math.ceil(fw * scale / stride) * stride
    return min(h, imgsz), min(w, imgsz)


@dataclass(slots=True)
class Letterbox:
    ratio: float
    pad_x: float
    pad_y: float


def letterbox(image: np.ndarray, size: tuple[int, int]) -> tuple[np.ndarray, Letterbox]:
    """Resize a BGR image into ``size`` (h, w) keeping aspect; return NCHW float32."""
    import cv2  # lazy

    h0, w0 = image.shape[:2]
    h, w = size
    ratio = min(h / h0, w / w0)
    nh, nw = round(h0 * ratio), round(w0 * ratio)
    pad_x, pad_y = (w - nw) / 2.0, (h - nh) / 2.0
    resized = cv2.resize(image, (nw, nh), interpolation=cv2.INTER_LINEAR)
    top, left = round(pad_y - 0.1), round(pad_x - 0.1)
    canvas = np.full((h, w, 3), PAD_VALUE, dtype=np.uint8)
    canvas[top : top + nh, left : left + nw] = resized
    # BGR HWC uint8 -> RGB CHW float32 in [0, 1], batch of one.
    blob = cv2.dnn.blobFromImage(canvas, 1.0 / 255.0, swapRB=True)
    return blob, Letterbox(ratio=ratio, pad_x=left, pad_y=top)


def decode(
    output: np.ndarray,
    box: Letterbox,
    frame_hw: tuple[int, int],
    conf: float,
    end2end: bool = False,
    iou: float = IOU_THRESHOLD,
    max_det: int = MAX_DET,
) -> tuple[np.ndarray, np.ndarray]:
    """Raw model output -> (xyxy boxes in frame px, confidences)."""
    import cv2  # lazy

    out = np.asarray(output, dtype=np.float32)
    if out.ndim == 3:
        out = out[0]
    if end2end:
        rows = out[out[:, 4] >= conf][:max_det]
        xyxy, scores = rows[:, :4].copy(), rows[:, 4]
    else:
        # (4 + nc, N) -> (N, 4 + nc)
        preds = out.T
        scores = preds[:, 4:].max(axis=1)
        keep = scores >= conf
        preds, scores = preds[keep], scores[keep]
        cx, cy, bw, bh = preds[:, 0], preds[:, 1], preds[:, 2], preds[:, 3]
        xyxy = np.stack([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], axis=1)
        if len(xyxy):
            xywh = np.stack([xyxy[:, 0], xyxy[:, 1], bw, bh], axis=1)
            idx = cv2.dnn.NMSBoxes(xywh.tolist(), scores.tolist(), conf, iou)
            idx = np.asarray(idx, dtype=np.int64).reshape(-1)[:max_det]
            xyxy, scores = xyxy[idx], scores[idx]
    if len(xyxy):
        xyxy[:, [0, 2]] = (xyxy[:, [0, 2]] - box.pad_x) / box.ratio
        xyxy[:, [1, 3]] = (xyxy[:, [1, 3]] - box.pad_y) / box.ratio
        fh, fw = frame_hw
        xyxy[:, [0, 2]] = xyxy[:, [0, 2]].clip(0, fw)
        xyxy[:, [1, 3]] = xyxy[:, [1, 3]].clip(0, fh)
    return xyxy.reshape(-1, 4), np.asarray(scores, dtype=np.float32).reshape(-1)


def _parse_meta(raw: dict[str, object]) -> dict[str, object]:
    """Ultralytics stores metadata values as Python literals in strings."""
    meta: dict[str, object] = {}
    for key, value in raw.items():
        if isinstance(value, str):
            try:
                value = ast.literal_eval(value)
            except (ValueError, SyntaxError):
                pass
        meta[key] = value
    return meta


class Runner(Protocol):
    fixed_size: tuple[int, int] | None  # (h, w) of a static-shape model
    end2end: bool

    def run(self, blob: np.ndarray) -> np.ndarray: ...


class OnnxRunner:
    """ONNX Runtime session with an explicit thread budget."""

    def __init__(self, path: str | Path, threads: int | None, device: str = "cpu") -> None:
        import onnxruntime as ort  # lazy: optional extra

        opts = ort.SessionOptions()
        if threads:
            opts.intra_op_num_threads = threads
            opts.inter_op_num_threads = 1
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        providers = ["CPUExecutionProvider"]
        if device.startswith("cuda"):
            providers.insert(0, "CUDAExecutionProvider")
        elif device == "dml":
            providers.insert(0, "DmlExecutionProvider")
        self.session = ort.InferenceSession(str(path), sess_options=opts, providers=providers)
        inp = self.session.get_inputs()[0]
        self._input = inp.name
        shape = inp.shape  # dims are ints when static, strings/None when dynamic
        self.fixed_size = (
            (int(shape[2]), int(shape[3]))
            if all(isinstance(d, int) for d in shape[2:])
            else None
        )
        meta = _parse_meta(self.session.get_modelmeta().custom_metadata_map)
        self.end2end = bool(meta.get("end2end", False))

    def run(self, blob: np.ndarray) -> np.ndarray:
        return self.session.run(None, {self._input: blob})[0]


class OpenVinoRunner:
    """OpenVINO compiled model; a dynamic model is compiled per input shape."""

    def __init__(self, path: str | Path, threads: int | None, device: str = "cpu") -> None:
        import openvino as ov  # lazy: optional extra

        p = Path(path)
        xml = p if p.suffix == ".xml" else next(p.glob("*.xml"))
        self._core = ov.Core()
        self._model = self._core.read_model(str(xml))
        self._device = "GPU" if device.startswith(("cuda", "gpu")) else "CPU"
        self._config: dict[str, object] = {"PERFORMANCE_HINT": "LATENCY"}
        if threads:
            self._config["INFERENCE_NUM_THREADS"] = threads
        pshape = self._model.inputs[0].get_partial_shape()
        self.fixed_size = (
            (pshape[2].get_length(), pshape[3].get_length()) if pshape.is_static else None
        )
        meta_path = xml.parent / "metadata.yaml"
        meta: dict[str, object] = {}
        if meta_path.is_file():
            import yaml

            meta = yaml.safe_load(meta_path.read_text(encoding="utf-8")) or {}
        self.end2end = bool(meta.get("end2end", False))
        self._compiled: dict[tuple[int, ...], object] = {}

    def _compiled_for(self, shape: tuple[int, ...]):
        compiled = self._compiled.get(shape)
        if compiled is None:
            model = self._model
            if self.fixed_size is None:
                model = self._model.clone()
                model.reshape({model.inputs[0]: list(shape)})
            compiled = self._core.compile_model(model, self._device, self._config)
            self._compiled[shape] = compiled
        return compiled

    def run(self, blob: np.ndarray) -> np.ndarray:
        compiled = self._compiled_for(tuple(blob.shape))
        return compiled(blob)[compiled.outputs[0]]


def load_runner(path: str | Path, threads: int | None, device: str = "cpu") -> Runner:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"exported model not found: {p}")
    if p.suffix == ".onnx":
        return OnnxRunner(p, threads, device)
    return OpenVinoRunner(p, threads, device)
