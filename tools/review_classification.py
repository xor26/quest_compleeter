"""Offline classification review: HTML overlay of detect -> classify -> draw.

Usage:
    python tools/review_classification.py                     # source + references
    python tools/review_classification.py --frames frames/source --samples 16

Runs the production path (the configured detector, ``Classifier``, and
``preview.draw_overlay`` — so the boxes carry the exact live label) over evenly
sampled frames from ``--frames`` plus every frame in ``frames/reference/``.
The reference cards are annotated with the operator's intended reaction so a
glance confirms the classifier agrees.

Output is a self-contained HTML file (base64 JPEGs), like tools/validate_model.py.
"""

from __future__ import annotations

import argparse
import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

# Operator intent for the pinned reference screenshots (filename -> reaction word).
REFERENCE_EXPECTED = {
    "foe.png": "foe",
    "friend.png": "friend",
    "friend2.png": "friend",
    "neutral.png": "neutral",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", default="configs/settings.yaml")
    parser.add_argument("--frames", default="frames/source",
                        help="directory of recorded frames to sample")
    parser.add_argument("--samples", type=int, default=12,
                        help="evenly spaced source frames to include (0 = all)")
    parser.add_argument("--ocr-mode", default="full", choices=["full", "fast", "rec"],
                        help="OCR pipeline to review (accuracy A/B for task 5.2)")
    parser.add_argument("--out", default="classification_review.html")
    return parser


def to_jpeg_base64(image, quality: int = 80) -> str:
    import cv2

    ok, buf = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise RuntimeError("JPEG encode failed")
    return base64.b64encode(buf.tobytes()).decode("ascii")


def sample_paths(image_dir: Path, count: int) -> list[Path]:
    paths = sorted(image_dir.glob("*.png"))
    if count <= 0 or len(paths) <= count:
        return paths
    step = len(paths) / count
    return [paths[int(i * step)] for i in range(count)]


def review_frame(path: Path, detector, classifier, expected: str | None) -> str | None:
    """Render one frame through the production path; return an HTML card."""
    import cv2

    from wowbot.preview import draw_overlay, label_for

    image = cv2.imread(str(path))
    if image is None:
        return None
    # Unrelated frames must not share cached reads; flush drains the OCR
    # worker, and a final classify copies the results onto the targets.
    classifier.reset()
    targets = list(detector.detect(image, 0.0))
    classifier.classify(image, targets)
    classifier.flush(timeout=30.0)
    classifier.classify(image, targets)
    annotated = draw_overlay(image, targets)
    b64 = to_jpeg_base64(annotated)

    rows = "".join(f"<li>{label_for(t)}</li>" for t in targets) or "<li>no targets</li>"
    expect = f" expected=<b>{expected}</b>" if expected else ""
    return (
        f"<figure><img src='data:image/jpeg;base64,{b64}'>"
        f"<figcaption>{path.name}{expect} &mdash; {len(targets)} target(s)"
        f"<ul>{rows}</ul></figcaption></figure>"
    )


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    from wowbot.config import load_config
    from wowbot.perception.classify import Classifier
    from wowbot.perception.detector import make_detector

    cfg = load_config(args.config)
    detector = make_detector(cfg.perception)
    # No tracker: sampled frames are unrelated, so a shared identity would let
    # one frame's cached name leak onto another's plate. Untracked targets read
    # fresh (see Classifier.classify), which is what an offline pass wants.
    classifier = Classifier(ocr_mode=args.ocr_mode)

    cards: list[str] = []

    # The four operator-labeled references first: their intent is known.
    ref_dir = Path("frames/reference")
    ref_hits = 0
    if ref_dir.is_dir():
        for path in sorted(ref_dir.glob("*.png")):
            card = review_frame(path, detector, classifier,
                                REFERENCE_EXPECTED.get(path.name))
            if card:
                cards.append(card)
                ref_hits += 1

    # Then evenly spaced frames from the recorded corpus.
    src_dir = Path(args.frames)
    src_total = src_with = 0
    if src_dir.is_dir():
        for path in sample_paths(src_dir, args.samples):
            card = review_frame(path, detector, classifier, None)
            if card:
                cards.append(card)
                src_total += 1
                if "no targets" not in card:
                    src_with += 1

    if not cards:
        print(f"error: no readable frames in {ref_dir} or {src_dir}", file=sys.stderr)
        return 1

    html = """<!doctype html><html><head><meta charset='utf-8'>
<title>classification review</title><style>
body {{ background:#222; color:#ddd; font-family:monospace; margin:0; padding:12px; }}
h1 {{ font-size:16px; }} h2 {{ font-size:14px; color:#9c9; }}
.grid {{ display:flex; flex-wrap:wrap; gap:8px; }}
figure {{ margin:0; width:520px; }} figcaption {{ font-size:11px; color:#9c9; padding-top:2px; }}
figcaption ul {{ margin:2px 0 0 14px; padding:0; list-style:disc; }}
img {{ display:block; width:100%; }}
</style></head><body>
<h1>detector={detector} &mdash; labels are the live preview format</h1>
<h2>frames/reference ({ref_hits} of {ref_count} &mdash; expected = operator intent)</h2>
<div class='grid'>{ref_cards}</div>
<h2>{frames} sampled from {source} ({src_with} with detections)</h2>
<div class='grid'>{src_cards}</div>
</body></html>""".format(
        detector=cfg.perception.detector,
        ref_hits=ref_hits,
        ref_count=len(REFERENCE_EXPECTED),
        ref_cards="".join(cards[:ref_hits]),
        frames=src_total,
        source=src_dir,
        src_with=src_with,
        src_cards="".join(cards[ref_hits:]),
    )
    Path(args.out).write_text(html, encoding="utf-8")
    print(f"review={args.out} reference={ref_hits} source={src_total} "
          f"with_detections={src_with}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
