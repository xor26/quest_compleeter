"""Smoke-test the YOLO toolchain: CUDA torch + ultralytics + a real captured frame.

Usage:
    python tools/smoke_yolo.py

Loads a pretrained COCO checkpoint (models/yolov8n.pt, downloaded on first run),
runs inference on one frame from MssGrabber, and prints versions, device, and
latency. Exits non-zero on ANY failure - never falls back silently to CPU.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from wowbot.capture.grabber import MssGrabber
from wowbot.config import load_config

CHECKPOINT = "models/yolov8n.pt"
CAPTURE_TIMEOUT_S = 5.0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/settings.yaml")
    args = parser.parse_args()

    try:
        import numpy as np
        import torch
        from ultralytics import YOLO
    except ImportError as exc:
        print(f"FAIL: missing dependency: {exc} (install with: pip install -e '.[yolo]')", file=sys.stderr)
        return 1

    cfg = load_config(args.config)
    device = cfg.perception.yolo.device
    print(
        f"torch {torch.__version__} | cuda runtime: {torch.version.cuda} | "
        f"cuda available: {torch.cuda.is_available()} | device: {device}"
    )

    if device.startswith("cuda") and (
        not torch.cuda.is_available() or torch.cuda.device_count() == 0
    ):
        print(
            f"FAIL: config requests device {device!r} but no CUDA device is usable "
            f"(cuda available: {torch.cuda.is_available()}, device count: {torch.cuda.device_count()}; "
            "CUDA build of torch missing, or CUDA_VISIBLE_DEVICES hides the GPU)",
            file=sys.stderr,
        )
        return 1

    # One real frame from the desktop; mss works with or without the game running.
    grabber = MssGrabber(cfg.capture)
    grabber.start()
    try:
        frame = None
        deadline = time.perf_counter() + CAPTURE_TIMEOUT_S
        while frame is None and time.perf_counter() < deadline:
            frame = grabber.latest()
            if frame is None:
                time.sleep(0.01)
    finally:
        grabber.stop()
    if frame is None:
        print(f"FAIL: no frame captured within {CAPTURE_TIMEOUT_S:.0f}s", file=sys.stderr)
        return 1

    image, _ = frame
    # mss yields BGRA; inference wants a contiguous 3-channel image.
    image = np.ascontiguousarray(image[:, :, :3])
    print(f"captured frame: {image.shape[1]}x{image.shape[0]}")

    try:
        Path(CHECKPOINT).parent.mkdir(parents=True, exist_ok=True)
        model = YOLO(CHECKPOINT)  # pretrained COCO weights; downloads on first run
        t0 = time.perf_counter()
        results = model.predict(image, device=device, verbose=False)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
    except Exception as exc:  # noqa: BLE001 - any failure must fail the smoke test
        print(f"FAIL: inference failed: {exc}", file=sys.stderr)
        return 1

    boxes = results[0].boxes
    detections = len(boxes) if boxes is not None else 0
    print(f"inference: {elapsed_ms:.1f} ms/frame | detections: {detections}")
    print("OK: YOLO toolchain verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
