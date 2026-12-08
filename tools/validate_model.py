"""Offline validation for the YOLO nameplate model: metrics + overlay review.

Usage:
    python tools/validate_model.py                       # best.pt on the val split
    python tools/validate_model.py --model best.pt --split val --samples 24
    python tools/validate_model.py --skip-metrics        # overlay only (faster)

Runs ultralytics validation on the labeled split (precision, recall, mAP50,
mAP50-95) and writes an HTML review page with ground-truth boxes (green) drawn
next to model predictions (red) on evenly spaced sample frames, embedded as
base64 JPEGs so the file is self-contained.
"""

from __future__ import annotations

import argparse
import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", default="best.pt", help="checkpoint to validate")
    parser.add_argument("--data", default="frames/labeled/data.yaml", help="dataset yaml")
    parser.add_argument("--split", default="val", choices=["train", "val"])
    parser.add_argument("--imgsz", type=int, default=1280, help="inference size (training size)")
    parser.add_argument("--conf", type=float, default=0.4, help="confidence threshold")
    parser.add_argument("--samples", type=int, default=24, help="frames in the overlay review")
    parser.add_argument("--out", default="val_review.html", help="overlay review output path")
    parser.add_argument("--device", default=None, help="cuda index or cpu (default: 0 if available)")
    parser.add_argument("--skip-metrics", action="store_true", help="skip ultralytics val, overlay only")
    return parser


def run_metrics(args: argparse.Namespace) -> dict[str, float]:
    from ultralytics import YOLO

    model = YOLO(args.model)
    results = model.val(
        data=args.data,
        split=args.split,
        imgsz=args.imgsz,
        device=args.device or "0",
        verbose=False,
        save_json=False,
        plots=False,
        project=".",
        name="validate_tmp",
        exist_ok=True,
    )
    # val() may leave an empty run directory behind; the report lives in --out.
    import shutil

    shutil.rmtree(Path("runs/detect/validate_tmp"), ignore_errors=True)
    for leftover in (Path("runs/detect"), Path("runs")):  # prune now-empty parents
        try:
            leftover.rmdir()
        except OSError:
            pass
    return {k: float(v) for k, v in results.results_dict.items() if k.startswith("metrics/")}


def load_gt(label_path: Path, width: int, height: int) -> list[tuple[float, float, float, float]]:
    """Read a YOLO label file into pixel-space (x, y, w, h) boxes."""
    boxes: list[tuple[float, float, float, float]] = []
    if not label_path.is_file():
        return boxes
    for line in label_path.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) != 5:
            continue
        _, cx, cy, bw, bh = (float(p) for p in parts)
        boxes.append(((cx - bw / 2) * width, (cy - bh / 2) * height, bw * width, bh * height))
    return boxes


def draw_boxes(image, gt_boxes, pred_boxes, confs):
    import cv2

    for (x, y, w, h) in gt_boxes:
        cv2.rectangle(image, (round(x), round(y)), (round(x + w), round(y + h)), (0, 200, 0), 2)
    for i, ((x, y, w, h), conf) in enumerate(zip(pred_boxes, confs)):
        cv2.rectangle(image, (round(x), round(y)), (round(x + w), round(y + h)), (0, 0, 255), 2)
        cv2.putText(
            image,
            f"{conf:.2f}",
            (round(x), max(12, round(y) - 4)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (0, 0, 255),
            1,
            cv2.LINE_AA,
        )
    return image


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


def build_review(args: argparse.Namespace, metrics: dict[str, float] | None) -> int:
    import cv2

    from wowbot.config import YoloConfig
    from wowbot.perception.yolo import YoloDetector

    dataset_root = Path(args.data).resolve().parent
    image_dir = dataset_root / "images" / args.split
    label_dir = dataset_root / "labels" / args.split
    if not image_dir.is_dir():
        print(f"error: no such directory: {image_dir}", file=sys.stderr)
        return 1

    paths = sample_paths(image_dir, args.samples)
    if not paths:
        print(f"error: no frames in {image_dir}", file=sys.stderr)
        return 1

    # Same detector class the bot uses, pointed at the model under test.
    detector = YoloDetector(
        YoloConfig(model_path=args.model, confidence=args.conf, device=args.device)
    )

    cards: list[str] = []
    with_detections = 0
    for path in paths:
        image = cv2.imread(str(path))
        if image is None:
            continue
        h, w = image.shape[:2]
        gt_boxes = load_gt(label_dir / f"{path.stem}.txt", w, h)
        targets = detector.detect(image, 0.0)
        pred_boxes = [t.bbox for t in targets]
        confs = [t.confidence for t in targets]
        if pred_boxes:
            with_detections += 1
        annotated = draw_boxes(image.copy(), gt_boxes, pred_boxes, confs)
        b64 = to_jpeg_base64(annotated)
        cards.append(
            f"<figure><img src='data:image/jpeg;base64,{b64}'>"
            f"<figcaption>{path.name} &nbsp; gt={len(gt_boxes)} pred={len(pred_boxes)}</figcaption></figure>"
        )

    metric_rows = ""
    if metrics:
        metric_rows = "".join(
            f"<tr><td>{key}</td><td>{value:.4f}</td></tr>" for key, value in sorted(metrics.items())
        )
        metric_rows = f"<table><tr><th>metric</th><th>value</th></tr>{metric_rows}</table>"

    html = """<!doctype html><html><head><meta charset='utf-8'>
<title>YOLO validation review</title><style>
body {{ background:#222; color:#ddd; font-family:monospace; margin:0; padding:12px; }}
h1 {{ font-size:16px; }} table {{ border-collapse:collapse; margin-bottom:14px; }}
td, th {{ border:1px solid #555; padding:3px 10px; font-size:13px; }}
.grid {{ display:flex; flex-wrap:wrap; gap:8px; }}
figure {{ margin:0; }} figcaption {{ font-size:11px; color:#9c9; padding-top:2px; }}
img {{ display:block; width:480px; }}
</style></head><body>
<h1>model={model} split={split} conf={conf} &mdash; green=ground truth, red=prediction</h1>
{metrics}
<p>frames reviewed: {total}, with detections: {hits}</p>
<div class='grid'>{cards}</div>
</body></html>""".format(
        model=args.model,
        split=args.split,
        conf=args.conf,
        metrics=metric_rows,
        total=len(cards),
        hits=with_detections,
        cards="".join(cards),
    )
    Path(args.out).write_text(html, encoding="utf-8")
    print(f"review={args.out} frames={len(cards)} with_detections={with_detections}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.device is None:
        import torch

        args.device = "0" if torch.cuda.is_available() else "cpu"

    metrics = None
    if not args.skip_metrics:
        metrics = run_metrics(args)
        for key, value in sorted(metrics.items()):
            print(f"{key}={value:.4f}")

    return build_review(args, metrics)


if __name__ == "__main__":
    raise SystemExit(main())
