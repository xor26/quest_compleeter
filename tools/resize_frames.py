"""Resize already-captured frames to the training resolution (in place).

Usage:
    python tools/resize_frames.py                     # frames/ -> 1280x544, update manifest.jsonl
    python tools/resize_frames.py --size 1280x544 --dry-run
    python tools/resize_frames.py --out frames_small  # write elsewhere, leave originals alone

Frames already at the target size are skipped, so the script is safe to re-run.
Manifest width/height fields are rewritten to the target size when resizing
in place; with --out the manifest is left untouched (records still describe the
originals).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

_FRAME_RE = re.compile(r"^frame_(\d{6})\.png$")
DEFAULT_SIZE = (1280, 544)  # (width, height)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--frames", default="frames", help="directory of frame_*.png files")
    parser.add_argument(
        "--size",
        default=f"{DEFAULT_SIZE[0]}x{DEFAULT_SIZE[1]}",
        help="target WxH, e.g. 1280x544",
    )
    parser.add_argument("--manifest", default="manifest.jsonl", help="manifest to keep in sync")
    parser.add_argument(
        "--out",
        default=None,
        help="output directory; omit to resize in place",
    )
    parser.add_argument("--dry-run", action="store_true", help="report what would change, write nothing")
    return parser


def parse_size(text: str) -> tuple[int, int]:
    match = re.fullmatch(r"(\d+)x(\d+)", text.strip().lower())
    if not match:
        raise argparse.ArgumentTypeError(f"size must look like 1280x544, got {text!r}")
    width, height = int(match.group(1)), int(match.group(2))
    if width <= 0 or height <= 0:
        raise argparse.ArgumentTypeError(f"size must be positive, got {text!r}")
    return width, height


def resize_frame(source: Path, dest: Path, size: tuple[int, int], dry_run: bool = False) -> str:
    """Resize one frame to ``size`` (width, height). Returns 'resized'|'skipped'|'failed'."""
    import cv2  # lazy

    width, height = size
    image = cv2.imread(str(source), cv2.IMREAD_UNCHANGED)
    if image is None:
        return "failed"
    if image.shape[1] == width and image.shape[0] == height:
        if not dry_run and dest != source:
            dest.write_bytes(source.read_bytes())
        return "skipped"
    if dry_run:
        return "resized"
    resized = cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA)
    if dest != source:
        dest.parent.mkdir(parents=True, exist_ok=True)
    # Write to a sibling temp file first so a failure never leaves a truncated PNG.
    tmp = dest.with_name(dest.name + ".tmp.png")
    if not cv2.imwrite(str(tmp), resized):
        return "failed"
    tmp.replace(dest)
    return "resized"


def update_manifest(path: Path, size: tuple[int, int], dry_run: bool) -> int:
    """Rewrite width/height on every manifest record to ``size``. Returns records changed."""
    if not path.is_file():
        return 0
    width, height = size
    lines = path.read_text(encoding="utf-8").splitlines()
    changed = 0
    out: list[str] = []
    for line in lines:
        if not line.strip():
            out.append(line)
            continue
        record = json.loads(line)
        if record.get("width") != width or record.get("height") != height:
            record["width"] = width
            record["height"] = height
            changed += 1
        out.append(json.dumps(record))
    if changed and not dry_run:
        path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return changed


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    size = parse_size(args.size)

    frames_dir = Path(args.frames)
    if not frames_dir.is_dir():
        print(f"error: no such directory: {frames_dir}", file=sys.stderr)
        return 1

    sources = sorted(p for p in frames_dir.iterdir() if _FRAME_RE.match(p.name))
    if not sources:
        print(f"error: no frame_*.png files in {frames_dir}", file=sys.stderr)
        return 1

    out_dir = Path(args.out) if args.out else None
    counts = {"resized": 0, "skipped": 0, "failed": 0}
    for source in sources:
        dest = out_dir / source.name if out_dir else source
        status = resize_frame(source, dest, size, args.dry_run)
        counts[status] += 1
        if status == "failed":
            print(f"error: failed to resize {source}", file=sys.stderr)

    manifest_changed = 0
    if out_dir is None:
        manifest_changed = update_manifest(Path(args.manifest), size, args.dry_run)

    mode = "would resize" if args.dry_run else "resized"
    print(
        f"{mode} {counts['resized']}/{len(sources)} frames to {size[0]}x{size[1]} "
        f"(already at size: {counts['skipped']}, failed: {counts['failed']})"
    )
    if out_dir is None:
        verb = "would update" if args.dry_run else "updated"
        print(f"{verb} {manifest_changed} manifest records to {size[0]}x{size[1]}")
    return 1 if counts["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
