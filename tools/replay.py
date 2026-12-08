"""Re-run perception over recorded frames, offline.

Usage:
    python tools/replay.py --frames data/frames

The point: iterate on thresholds/detectors without a live game or input.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from wowbot.config import load_config
from wowbot.perception.detector import make_detector


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/settings.yaml")
    parser.add_argument("--frames", default="data/frames")
    args = parser.parse_args()

    import cv2  # lazy

    cfg = load_config(args.config)
    detector = make_detector(cfg.perception)
    paths = sorted(Path(args.frames).rglob("*.png"))
    if not paths:
        print(f"no frames found in {args.frames}")
        return 1

    total = 0
    hits = 0
    start = time.perf_counter()
    for path in paths:
        image = cv2.imread(str(path))
        if image is None:
            continue
        total += 1
        if detector.detect(image, time.perf_counter()):
            hits += 1
    elapsed = time.perf_counter() - start
    print(f"frames={total} with_targets={hits} elapsed={elapsed:.2f}s "
          f"({elapsed / max(1, total) * 1000:.1f}ms/frame)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
