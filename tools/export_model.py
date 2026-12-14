"""Export the YOLO checkpoint to ONNX and/or OpenVINO for faster CPU inference.

Usage:
    python tools/export_model.py                         # best.pt -> best.onnx + best_openvino_model/
    python tools/export_model.py --format onnx
    python tools/export_model.py --static --imgsz 416x960  # fixed rectangle
    python tools/export_model.py --format openvino --int8 --data frames/labeled/data.yaml

By default the export is *dynamic* (any input size): the bot runs it at the
capture-aspect rectangle (``perception.yolo.imgsz: 960`` on a 3440x1440
capture -> 960x416) while ``tools/validate_model.py`` can still score it at
its square validation size. ``--static`` pins one ``HxW``; set
``perception.yolo.imgsz: [H, W]`` to match (the detector refuses a mismatch).

After exporting, run ``tools/validate_model.py --model <exported>`` and keep a
variant only if its mAP50 is within 0.01 of ``best.pt``; then compare speed
with ``tools/bench_detection.py``.
"""

from __future__ import annotations

import argparse
import math
import shutil
import sys
from pathlib import Path


def parse_size(text: str) -> int | tuple[int, int]:
    """``960`` -> 960; ``416x960`` -> (416, 960) (height x width)."""
    if "x" in text.lower():
        h, w = text.lower().split("x", 1)
        return int(h), int(w)
    return int(text)


def aspect_size(width: int, capture: tuple[int, int], stride: int = 32) -> tuple[int, int]:
    """(h, w) for an input ``width`` wide at the capture's aspect, stride-rounded."""
    cw, ch = capture
    return math.ceil(ch * width / cw / stride) * stride, width


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", default="best.pt", help="PyTorch checkpoint to export")
    parser.add_argument(
        "--format",
        choices=["onnx", "openvino", "all"],
        default="all",
        help="export target(s)",
    )
    parser.add_argument(
        "--imgsz",
        type=parse_size,
        default=None,
        help="static input as HxW (or a width; height then follows --capture). "
        "Only used with --static.",
    )
    parser.add_argument(
        "--capture",
        default="3440x1440",
        help="capture resolution WxH, for the aspect of a static input",
    )
    parser.add_argument("--static", action="store_true", help="fixed input shape")
    parser.add_argument("--half", action="store_true", help="FP16 weights (OpenVINO)")
    parser.add_argument("--int8", action="store_true", help="INT8 quantization (OpenVINO, NNCF)")
    parser.add_argument(
        "--data",
        default="frames/labeled/data.yaml",
        help="dataset yaml for INT8 calibration",
    )
    parser.add_argument("--out-dir", default=None, help="move exports here (default: next to model)")
    return parser


def export(args: argparse.Namespace) -> list[Path]:
    from ultralytics import YOLO  # lazy: needs the yolo extra

    formats = ["onnx", "openvino"] if args.format == "all" else [args.format]
    if args.static:
        cw, ch = (int(v) for v in args.capture.lower().split("x"))
        size = args.imgsz if args.imgsz is not None else 960
        imgsz = size if isinstance(size, tuple) else aspect_size(size, (cw, ch))
    else:
        # Dynamic models still need a trace size; the model's own default.
        imgsz = 640

    outputs: list[Path] = []
    for fmt in formats:
        kwargs: dict[str, object] = {
            "format": fmt,
            "imgsz": list(imgsz) if isinstance(imgsz, tuple) else imgsz,
            "dynamic": not args.static,
        }
        if fmt == "onnx":
            kwargs["simplify"] = True
        if fmt == "openvino":
            kwargs["half"] = args.half
            if args.int8:
                kwargs.update(int8=True, data=args.data)
        model = YOLO(args.model)  # fresh per format: export mutates the model
        out = Path(model.export(**kwargs))
        if args.out_dir:
            dest = Path(args.out_dir) / out.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                shutil.rmtree(dest) if dest.is_dir() else dest.unlink()
            out = Path(shutil.move(str(out), dest))
        outputs.append(out)
        shape = f"static {list(imgsz)}" if args.static else "dynamic"
        print(f"exported {fmt}: {out} ({shape})")
    return outputs


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not Path(args.model).exists():
        print(f"error: {args.model} not found", file=sys.stderr)
        return 1
    if args.int8 and args.format == "onnx":
        print("error: --int8 is supported for openvino only", file=sys.stderr)
        return 1
    try:
        export(args)
    except ImportError as exc:
        print(f"error: {exc} (pip install -e '.[yolo,export]')", file=sys.stderr)
        return 1
    print("next: python tools/validate_model.py --model <exported> ; "
          "python tools/bench_detection.py --model <exported>")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
