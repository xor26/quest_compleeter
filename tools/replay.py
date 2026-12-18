"""Re-run perception over recorded frames, or a recorded session through the brain.

Usage:
    python tools/replay.py --frames data/frames
    python tools/replay.py --session data/telemetry/20261218-201500 [--perception]
                           [--config configs/settings.yaml] [--tolerance 0.3]

--session feeds the brain each tick's recorded targets and bridge reading on
the recorded clock and lists the actions that differ from the recording. It
uses the settings the session was recorded with unless --config is given.
--perception also re-runs the detector and reaction classifier on the saved
frames and lists frames whose hostile-plate count changed. Exit code 0 = no
differences, 2 = differences.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from wowbot.config import load_config
from wowbot.perception.detector import make_detector


def replay(args: argparse.Namespace) -> int:
    import cv2  # lazy

    from wowbot.perception.classify import Classifier
    from wowbot.telemetry.replay import format_result, replay_session, session_settings

    session = Path(args.session)
    if not (session / "decisions.jsonl").exists():
        print(f"no decisions.jsonl in {session}")
        return 1
    settings = load_config(args.config) if args.config else session_settings(session)
    perceive = None
    classifier = None
    if args.perception:
        detector = make_detector(settings.perception)
        classifier = Classifier(ocr_enabled=False)  # reactions only: that is what the brain uses

        def perceive(image, ts):
            targets = list(detector.detect(image, ts))
            classifier.classify(image, targets)
            return targets

    try:
        result = replay_session(
            session, settings, tolerance=args.tolerance, perceive=perceive,
            load_frame=lambda path: cv2.imread(str(path)),
        )
    finally:
        if classifier is not None:
            classifier.close()
    print(format_result(result))
    return 0 if result.same else 2


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=None,
                        help="settings file (default: configs/settings.yaml for --frames, "
                             "the recorded settings for --session)")
    parser.add_argument("--frames", default="data/frames")
    parser.add_argument("--session", default=None, help="recorded session folder")
    parser.add_argument("--perception", action="store_true",
                        help="--session: also re-run detector and classifier on saved frames")
    parser.add_argument("--tolerance", type=float, default=0.3,
                        help="--session: seconds a press may move and still match")
    args = parser.parse_args()
    if args.session:
        return replay(args)

    import cv2  # lazy

    cfg = load_config(args.config or "configs/settings.yaml")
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
