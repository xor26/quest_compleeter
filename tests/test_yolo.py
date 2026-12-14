"""Tests for the YOLO detector's predict call (device/imgsz are explicit)."""

from __future__ import annotations

import numpy as np

from wowbot.config import YoloConfig
from wowbot.perception.yolo import YoloDetector


class _Boxes:
    xyxy = np.array([[10.2, 20.4, 70.6, 40.8]])
    conf = np.array([0.87])


class _Result:
    boxes = _Boxes()


class _Model:
    def __init__(self) -> None:
        self.kwargs: dict[str, object] = {}
        self.image: np.ndarray | None = None

    def predict(self, image, **kwargs):
        self.image = image
        self.kwargs = kwargs
        return [_Result()]


def test_detect_passes_configured_inference_size_and_device() -> None:
    model = _Model()
    detector = YoloDetector(YoloConfig(model_path="best.pt", device="cpu", imgsz=960))
    detector._model = model
    frame = np.full((100, 200, 4), 30, dtype=np.uint8)

    targets = detector.detect(frame, 1.25)

    assert model.kwargs["imgsz"] == 960
    assert model.kwargs["device"] == "cpu"
    assert model.kwargs["conf"] == 0.4
    assert model.image is not None and model.image.shape == (100, 200, 3)
    assert len(targets) == 1
    assert targets[0].bbox == (10, 20, 60, 20)
    assert targets[0].confidence == 0.87
    assert targets[0].timestamp == 1.25


def test_detect_forwards_bgr_frames_unchanged() -> None:
    model = _Model()
    detector = YoloDetector(YoloConfig(imgsz=640, device="cpu"))
    detector._model = model
    frame = np.full((100, 200, 3), 30, dtype=np.uint8)
    detector.detect(frame, 0.0)
    assert model.kwargs["imgsz"] == 640
    assert model.image is not None and model.image.shape == frame.shape


def test_bgra_frames_become_contiguous_bgr() -> None:
    model = _Model()
    detector = YoloDetector(YoloConfig(imgsz=960, device="cpu"))
    detector._model = model
    frame = np.full((100, 200, 4), 30, dtype=np.uint8)
    detector.detect(frame, 0.0)
    assert model.image is not None
    assert model.image.flags["C_CONTIGUOUS"]


def test_ultralytics_speed_split_reported() -> None:
    class _TimedResult(_Result):
        def __init__(self) -> None:
            self.speed = {"preprocess": 1.5, "inference": 80.0, "postprocess": 0.5}

    class _TimedModel(_Model):
        def predict(self, image, **kwargs):
            super().predict(image, **kwargs)
            return [_TimedResult()]

    detector = YoloDetector(YoloConfig(imgsz=960, device="cpu"))
    detector._model = _TimedModel()
    detector.detect(np.zeros((100, 200, 3), dtype=np.uint8), 0.0)
    assert detector.last_timings["infer"] == 80.0
    assert detector.last_timings["postprocess"] == 0.5
    assert detector.last_timings["preprocess"] >= 1.5


def test_rect_imgsz_passed_as_list() -> None:
    model = _Model()
    detector = YoloDetector(YoloConfig(imgsz=(416, 960), device="cpu"))
    detector._model = model
    detector.detect(np.zeros((100, 200, 3), dtype=np.uint8), 0.0)
    assert model.kwargs["imgsz"] == [416, 960]


def test_torch_thread_budget_applied_on_load(monkeypatch) -> None:
    import sys
    from types import SimpleNamespace

    calls: list[int] = []
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(set_num_threads=calls.append))
    monkeypatch.setitem(
        sys.modules, "ultralytics", SimpleNamespace(YOLO=lambda path: _Model())
    )
    detector = YoloDetector(YoloConfig(model_path="best.pt", threads=3))
    detector._load()
    assert calls == [3]
