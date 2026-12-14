"""Offline detection benchmark: per-stage latency at live resolution, under load.

Usage:
    python tools/bench_detection.py                              # configured model
    python tools/bench_detection.py --model best.onnx --threads 2,4,6
    python tools/bench_detection.py --model best_openvino_model --imgsz 960 --load 8
    python tools/bench_detection.py --ocr full,fast              # + OCR read cost

Frames from ``--frames`` (default ``frames/source``) are upscaled to
``--size`` (default 3440x1440, the live capture) and converted to BGRA like the
grabber's output, then run through the bot's own ``YoloDetector``. ``--load N``
starts N busy-loop processes for the duration to imitate the game's CPU use;
pick N close to the number of cores the game keeps busy. Each value in
``--threads`` is a separate run; the table compares them.

``--ocr`` additionally times one OCR read per mode on plates the detector
found (speed only - judge accuracy with tools/review_classification.py).
"""

from __future__ import annotations

import argparse
import multiprocessing as mp
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


def _busy(stop) -> None:  # pragma: no cover - runs in a child process
    x = 0
    while not stop.is_set():
        for _ in range(100_000):
            x += 1


def parse_size(text: str) -> tuple[int, int]:
    w, h = text.lower().split("x", 1)
    return int(w), int(h)


def parse_imgsz(text: str) -> int | tuple[int, int]:
    if "x" in text.lower():
        h, w = text.lower().split("x", 1)
        return int(h), int(w)
    return int(text)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", default="configs/settings.yaml")
    parser.add_argument("--model", default=None, help="override perception.yolo.model_path")
    parser.add_argument("--imgsz", type=parse_imgsz, default=None, help="960 or HxW")
    parser.add_argument("--threads", default=None, help="comma list, e.g. 2,4,6 (0 = runtime default)")
    parser.add_argument("--frames", default="frames/source")
    parser.add_argument("--size", type=parse_size, default=(3440, 1440), help="WxH")
    parser.add_argument("-n", "--count", type=int, default=40, help="timed frames per run")
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--load", type=int, default=0, help="busy-loop processes")
    parser.add_argument("--ocr", default="", help="comma list of OCR modes to time")
    return parser


def load_frames(folder: str, size: tuple[int, int], count: int) -> list:
    import cv2
    import numpy as np

    paths = sorted(Path(folder).glob("*.png")) + sorted(Path(folder).glob("*.jpg"))
    frames = []
    if paths:
        step = max(1, len(paths) // count)
        for path in paths[::step][:count]:
            image = cv2.imread(str(path))
            if image is not None:
                frames.append(cv2.cvtColor(cv2.resize(image, size), cv2.COLOR_BGR2BGRA))
    if not frames:
        print(f"warning: no frames in {folder}; timing on synthetic noise (no detections)")
        rng = np.random.default_rng(0)
        noise = rng.integers(0, 255, (size[1], size[0], 4), dtype=np.uint8)
        frames = [cv2.GaussianBlur(noise, (15, 15), 0)]
    return frames


def bench_detector(yolo_cfg, frames: list, count: int, warmup: int):
    from wowbot.perception.yolo import YoloDetector
    from wowbot.telemetry.metrics import LatencyTracker

    detector = YoloDetector(yolo_cfg)
    for i in range(warmup):
        detector.detect(frames[i % len(frames)], 0.0)
    metrics = LatencyTracker(window=count)
    found = []
    start = time.perf_counter()
    for i in range(count):
        frame = frames[i % len(frames)]
        t0 = time.perf_counter()
        targets = detector.detect(frame, 0.0)
        total = (time.perf_counter() - t0) * 1000.0
        metrics.record({**detector.last_timings, "total": total})
        if targets and len(found) < 8:
            found.append((frame, targets[0].bbox))
    fps = count / (time.perf_counter() - start)
    return metrics, fps, found


def bench_ocr(modes: list[str], plates: list, threads: int) -> None:
    from wowbot.perception.classify import Classifier
    from wowbot.telemetry.metrics import percentile

    if not plates:
        print("ocr: no detections to read - skipped")
        return
    for mode in modes:
        clf = Classifier(ocr_threads=threads, ocr_mode=mode)
        try:
            engine = clf._new_engine()
        except ImportError:
            print("ocr: rapidocr not installed (pip install -e '.[ocr]')")
            return
        times = []
        for frame, bbox in plates:
            crop = clf._ocr_input(frame[:, :, :3], bbox)
            clf._recognize(engine, crop)  # warm
            t0 = time.perf_counter()
            clf._recognize(engine, crop)
            times.append((time.perf_counter() - t0) * 1000.0)
        print(f"ocr {mode:<5} threads={threads}: p50 {percentile(times, 50):7.1f} ms  "
              f"p95 {percentile(times, 95):7.1f} ms  ({len(times)} plates)")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    from wowbot.config import load_config
    from wowbot.perception import runtime

    cfg = load_config(args.config)
    base = cfg.perception.yolo
    if args.model:
        base = base.model_copy(update={"model_path": args.model})
    if args.imgsz is not None:
        base = base.model_copy(update={"imgsz": args.imgsz})
    thread_list = (
        [int(t) or None for t in args.threads.split(",")] if args.threads else [base.threads]
    )

    if len(thread_list) > 1 and not runtime.is_exported(base.model_path):
        print("note: torch's thread count is process-wide - for a .pt model run one "
              "--threads value per invocation, or the rows are not comparable")
    frames = load_frames(args.frames, args.size, args.count)
    print(f"model={base.model_path} imgsz={base.imgsz} frames={len(frames)} "
          f"size={args.size[0]}x{args.size[1]} load={args.load}")

    stop = mp.Event()
    workers = [mp.Process(target=_busy, args=(stop,), daemon=True) for _ in range(args.load)]
    for w in workers:
        w.start()
    plates: list = []
    try:
        rows = []
        for threads in thread_list:
            cfg_run = base.model_copy(update={"threads": threads})
            metrics, fps, found = bench_detector(cfg_run, frames, args.count, args.warmup)
            plates = plates or found
            rows.append((threads, metrics, fps))
        stages = ["preprocess", "infer", "postprocess", "total"]
        print(f"{'threads':>7} " + " ".join(f"{s + ' p50/p95':>22}" for s in stages)
              + f" {'fps':>6}")
        for threads, metrics, fps in rows:
            cells = " ".join(
                f"{metrics.p50(s):10.1f}/{metrics.p95(s):<10.1f}" for s in stages
            )
            print(f"{threads or 'all':>7} {cells} {fps:6.1f}")
        if args.ocr:
            bench_ocr([m.strip() for m in args.ocr.split(",") if m.strip()], plates,
                      cfg.perception.ocr_threads)
    finally:
        stop.set()
        for w in workers:
            w.join(timeout=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
