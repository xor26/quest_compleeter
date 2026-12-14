"""Tests for the exported-model runtime: sizing, letterbox, decode, detector wiring."""

from __future__ import annotations

import numpy as np
import pytest

from wowbot.config import YoloConfig
from wowbot.perception import runtime
from wowbot.perception.yolo import YoloDetector


def test_is_exported() -> None:
    assert runtime.is_exported("best.onnx")
    assert runtime.is_exported("best_openvino_model")
    assert runtime.is_exported("best_openvino_model/best.xml")
    assert not runtime.is_exported("best.pt")


@pytest.mark.parametrize(
    ("imgsz", "frame_hw", "expected"),
    [
        (960, (1440, 3440), (416, 960)),  # 21:9 live capture
        (960, (544, 1280), (416, 960)),  # corpus frames
        (640, (1080, 1920), (384, 640)),
        (960, (960, 960), (960, 960)),
        ((416, 960), (1440, 3440), (416, 960)),  # explicit [h, w]
    ],
)
def test_input_size_follows_frame_aspect(imgsz, frame_hw, expected) -> None:
    assert runtime.input_size(imgsz, frame_hw) == expected


def _frame() -> np.ndarray:
    return np.zeros((1440, 3440, 3), dtype=np.uint8)


def test_letterbox_shape_and_padding() -> None:
    blob, box = runtime.letterbox(_frame(), (416, 960))
    assert blob.shape == (1, 3, 416, 960)
    assert blob.dtype == np.float32
    assert box.ratio == pytest.approx(960 / 3440)
    # 1440 * 0.279 = 402 rows of image, 14 rows of padding split top/bottom.
    assert box.pad_x == 0
    assert box.pad_y == 7
    assert blob[0, 0, 0, 0] == pytest.approx(114 / 255)  # grey pad row


def _raw_output(boxes_xywh_scores: list[tuple[float, float, float, float, float]]) -> np.ndarray:
    """(1, 4 + nc, N) like a YOLOv8/11 head with one class."""
    arr = np.array(boxes_xywh_scores, dtype=np.float32).T  # (5, N)
    return arr[None]


def test_decode_maps_back_to_frame_pixels() -> None:
    _, box = runtime.letterbox(_frame(), (416, 960))
    # One plate at input (480, 200) 40x10, plus a low-score box to drop.
    out = _raw_output([(480, 200, 40, 10, 0.9), (100, 100, 20, 20, 0.1)])
    xyxy, conf = runtime.decode(out, box, (1440, 3440), conf=0.4)
    assert conf.tolist() == pytest.approx([0.9])
    x1, y1, x2, y2 = xyxy[0]
    r = 960 / 3440
    assert x1 == pytest.approx((480 - 20) / r, abs=0.5)
    assert y1 == pytest.approx((200 - 5 - 7) / r, abs=0.5)
    assert x2 - x1 == pytest.approx(40 / r, abs=0.5)
    assert y2 - y1 == pytest.approx(10 / r, abs=0.5)


def test_decode_suppresses_overlapping_duplicates() -> None:
    _, box = runtime.letterbox(_frame(), (416, 960))
    out = _raw_output([(480, 200, 40, 10, 0.9), (481, 200, 40, 10, 0.8), (700, 300, 40, 10, 0.7)])
    _, conf = runtime.decode(out, box, (1440, 3440), conf=0.4)
    assert sorted(conf.tolist(), reverse=True) == pytest.approx([0.9, 0.7])


def test_decode_end2end_rows() -> None:
    _, box = runtime.letterbox(_frame(), (416, 960))
    out = np.array([[[460, 195, 500, 205, 0.8, 0], [0, 0, 1, 1, 0.1, 0]]], dtype=np.float32)
    xyxy, conf = runtime.decode(out, box, (1440, 3440), conf=0.4, end2end=True)
    assert len(xyxy) == 1 and conf[0] == pytest.approx(0.8)


def test_decode_empty() -> None:
    _, box = runtime.letterbox(_frame(), (416, 960))
    xyxy, conf = runtime.decode(np.zeros((1, 5, 0), np.float32), box, (1440, 3440), conf=0.4)
    assert xyxy.shape == (0, 4) and conf.shape == (0,)


class _FakeRunner:
    def __init__(self, fixed_size=None) -> None:
        self.fixed_size = fixed_size
        self.end2end = False
        self.blob_shape = None

    def run(self, blob: np.ndarray) -> np.ndarray:
        self.blob_shape = blob.shape
        return _raw_output([(480, 200, 40, 10, 0.9)])


def test_detector_runs_exported_model_with_rect_input_and_timings() -> None:
    detector = YoloDetector(YoloConfig(model_path="best.onnx", imgsz=960))
    runner = _FakeRunner()
    detector._runner = runner
    frame = np.zeros((1440, 3440, 4), dtype=np.uint8)  # BGRA like the grabber
    targets = detector.detect(frame, 2.0)
    assert runner.blob_shape == (1, 3, 416, 960)
    assert len(targets) == 1 and targets[0].timestamp == 2.0
    assert set(detector.last_timings) == {"preprocess", "infer", "postprocess"}


def test_fixed_shape_model_rejects_mismatched_imgsz() -> None:
    detector = YoloDetector(YoloConfig(model_path="best.onnx", imgsz=960))
    with pytest.raises(ValueError, match=r"\[416, 960\]"):
        detector._check_size(_FakeRunner(fixed_size=(416, 960)))
    ok = YoloDetector(YoloConfig(model_path="best.onnx", imgsz=(416, 960)))
    ok._check_size(_FakeRunner(fixed_size=(416, 960)))  # no error
    ok._check_size(_FakeRunner(fixed_size=None))  # dynamic: anything goes


def test_onnx_runner_applies_thread_budget(tmp_path) -> None:
    onnx = pytest.importorskip("onnx")
    pytest.importorskip("onnxruntime")
    from onnx import TensorProto, helper

    # Identity-ish graph: input (1,3,H,W) -> ReduceMean -> output.
    inp = helper.make_tensor_value_info("images", TensorProto.FLOAT, [1, 3, 32, 64])
    out = helper.make_tensor_value_info("output0", TensorProto.FLOAT, None)
    node = helper.make_node("Identity", ["images"], ["output0"])
    model = helper.make_model(helper.make_graph([node], "g", [inp], [out]))
    model.opset_import[0].version = 13
    model.ir_version = 8
    path = tmp_path / "m.onnx"
    onnx.save(model, path)
    runner = runtime.OnnxRunner(path, threads=2)
    assert runner.fixed_size == (32, 64)
    opts = runner.session.get_session_options()
    assert opts.intra_op_num_threads == 2
    assert opts.inter_op_num_threads == 1
