"""Capture frames on an interval for YOLO training.

Usage:
    # short smoke run (frames go to frames/source/):
    python tools/collect_data.py --minutes 0.05 --interval 0.2
    # near-duplicate suppression off; every sampled frame is saved:
    python tools/collect_data.py --minutes 0.05 --dedup-threshold 0

Sample faster than 2s so moving targets are covered, then subsample/label.
Every saved frame is appended to manifest.jsonl at the training resolution
(FRAME_SIZE, default 1280x544; override with --size WxH or --size native).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from wowbot.capture.grabber import MssGrabber
from wowbot.config import load_config

# Remove scenario-specific handling - we'll use a single directory
SCENARIO = None  # No specific scenario needed anymore
MANIFEST_NAME = "manifest.jsonl"
# frames/ layout: source/ holds raw captures, preview/ review copies,
# labeled/ the YOLO dataset. This script only writes into source/.
SOURCE_DIR_NAME = "source"
THUMBNAIL_SIZE = (64, 36)
# Training resolution: every saved frame is downscaled to this (width, height)
# at capture time so the corpus is uniform and files stay small. The native
# capture is 3440x1440; 1280x544 keeps nameplates legible (~1.5% aspect squash).
FRAME_SIZE = (1280, 544)
DEFAULT_DEDUP_THRESHOLD = 0.02
_SEQUENCE_RE = re.compile(r"^frame_(\d{6})\.png$")


def parse_size(text: str) -> tuple[int, int] | None:
    """Parse a ``WxH`` size string; ``native`` (or empty) means no resizing."""
    text = text.strip().lower()
    if text in ("", "native", "none", "off"):
        return None
    match = re.fullmatch(r"(\d+)x(\d+)", text)
    if not match:
        raise argparse.ArgumentTypeError(f"size must look like 1280x544 or 'native', got {text!r}")
    width, height = int(match.group(1)), int(match.group(2))
    if width <= 0 or height <= 0:
        raise argparse.ArgumentTypeError(f"size must be positive, got {text!r}")
    return width, height


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", default="configs/settings.yaml")
    parser.add_argument(
        "--out",
        default="frames",
        help=f"output root; frames go to <out>/{SOURCE_DIR_NAME}/",
    )
    parser.add_argument("--interval", type=float, default=1, help="seconds between frames")
    parser.add_argument("--minutes", type=float, default=10.0)
    parser.add_argument(
        "--size",
        type=parse_size,
        default=FRAME_SIZE,
        metavar="WxH",
        help="saved frame resolution, e.g. 1280x544 ('native' disables resizing)",
    )
    parser.add_argument(
        "--dedup-threshold",
        type=float,
        default=DEFAULT_DEDUP_THRESHOLD,
        help="near-duplicate threshold in [0,1]; 0 disables suppression",
    )
    return parser


def next_sequence(out_dir: Path) -> int:
    """Highest frame_%06d.png sequence in ``out_dir`` plus one (0 when empty)."""
    if not out_dir.is_dir():
        return 0
    highest = -1
    for path in out_dir.iterdir():
        match = _SEQUENCE_RE.match(path.name)
        if match:
            highest = max(highest, int(match.group(1)))
    return highest + 1


def _thumbnail(image: Any) -> Any:
    import cv2  # lazy

    if image.ndim == 3 and image.shape[2] == 4:
        gray = cv2.cvtColor(image, cv2.COLOR_BGRA2GRAY)
    else:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray, THUMBNAIL_SIZE, interpolation=cv2.INTER_AREA)


def _is_near_duplicate(previous: Any, current: Any, threshold: float) -> bool:
    import cv2  # lazy

    mean_abs_diff = cv2.mean(cv2.absdiff(previous, current))[0] / 255.0
    return mean_abs_diff <= threshold


def _record_file(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _sample(grabber: Any, interval: float, deadline: float) -> Iterator[Any]:
    while time.time() < deadline:
        frame = grabber.latest()
        if frame is not None:
            yield frame[0]
        time.sleep(interval)


def capture(
    frames: Iterable[Any],
    *,
    out_dir: Path,
    manifest_path: Path,
    root: Path,
    session: str,
    dedup_threshold: float = DEFAULT_DEDUP_THRESHOLD,
    start_time: float,
    expected_frames: int,
    frame_size: tuple[int, int] | None = FRAME_SIZE,
) -> tuple[int, int, int]:
    """Save frames under ``out_dir``, appending one manifest record per saved frame.

    ``frame_size`` is the saved resolution ``(width, height)``; captured frames
    are downscaled to it before dedup and encoding (``None`` keeps the native
    size). Returns ``(saved, skipped, failed)``. KeyboardInterrupt ends the run
    but keeps every frame saved so far, together with its manifest record.
    """
    import cv2  # lazy

    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)

    saved = 0
    skipped = 0
    failed = 0
    sequence = next_sequence(out_dir)
    previous_thumb = None
    try:
        for image in frames:
            if frame_size is not None and (image.shape[1], image.shape[0]) != frame_size:
                image = cv2.resize(image, frame_size, interpolation=cv2.INTER_AREA)
            thumb = _thumbnail(image)
            if (
                dedup_threshold > 0
                and previous_thumb is not None
                and _is_near_duplicate(previous_thumb, thumb, dedup_threshold)
            ):
                skipped += 1
                continue
            path = out_dir / f"frame_{sequence:06d}.png"
            if not cv2.imwrite(str(path), image):
                failed += 1
                continue
                
            record = {
                "file": _record_file(path, root),
                "ts": datetime.now(UTC).isoformat(),
                "session": session,
                # Remove scenario field since we're using one directory now
                "width": int(image.shape[1]),
                "height": int(image.shape[0]),
            }
            with manifest_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record) + "\n")
            previous_thumb = thumb
            saved += 1
            sequence += 1
            
            # Show frame count while working with more detailed progress
            if saved % 20 == 0:  # Print every 20 frames for less frequent updates but still informative
                elapsed_time = time.time() - start_time
                estimated_total_time = (elapsed_time / saved) * expected_frames
                remaining_time = estimated_total_time - elapsed_time
                print(f"Captured {saved}/{expected_frames} frames ({saved/expected_frames*100:.1f}%) - "
                      f"Elapsed: {elapsed_time:.0f}s, Remaining: {remaining_time:.0f}s")
            elif saved == 1:  # Print first frame immediately
                print(f"Captured first frame ({saved})...")
    except KeyboardInterrupt:
        pass
    return saved, skipped, failed


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    out_root = Path(args.out).resolve()
    # Raw captures live in <out>/source/ alongside preview/ and labeled/.
    out_dir = out_root / SOURCE_DIR_NAME
    manifest_path = out_root.parent / MANIFEST_NAME
    root = Path(__file__).resolve().parent.parent
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"error: cannot write frames to {out_dir}: {exc}", file=sys.stderr)
        return 1

    cfg = load_config(args.config)
    grabber = MssGrabber(cfg.capture)
    grabber.start()
    session = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    deadline = time.time() + args.minutes * 60.0
    start_time = time.time()
    
    # Calculate expected number of frames
    expected_frames = int(args.minutes * 60.0 / args.interval)
    print(f"Starting frame collection: {expected_frames} frames expected over {args.minutes} minutes")
    
    try:
        saved, skipped, failed = capture(
            _sample(grabber, args.interval, deadline),
            out_dir=out_dir,
            manifest_path=manifest_path,
            root=root,
            session=session,
            dedup_threshold=args.dedup_threshold,
            start_time=start_time,
            expected_frames=expected_frames,
            frame_size=args.size,
        )
    finally:
        grabber.stop()

    print(f"saved={saved} skipped={skipped} failed={failed} out={out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
