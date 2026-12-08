"""One-off: repair manifest.jsonl after frames/ was reorganized into source/.

- Rewrites `frames/frame_*.png` -> `frames/source/frame_*.png`.
- Syncs width/height with the actual PNG header (the corpus was resized to
  1280x544 after capture, but records still claimed the native 3440x1440).
- Drops stale duplicate records: sessions that restarted the sequence
  overwrote files, so the last record per file describes its current content.
- Verifies every record points at a file that exists, then swaps the manifest
  atomically (temp file + os.replace).

Safe to re-run: already-repaired paths/dimensions are left alone.
"""

from __future__ import annotations

import json
import os
import struct
import tempfile
from pathlib import Path

MANIFEST = Path("manifest.jsonl")
OLD_PREFIX = "frames/"
NEW_PREFIX = "frames/source/"


def png_size(path: Path) -> tuple[int, int]:
    """(width, height) from the PNG IHDR chunk - no image decode needed."""
    with path.open("rb") as handle:
        header = handle.read(24)
    if header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError(f"not a PNG: {path}")
    return struct.unpack(">II", header[16:24])


def main() -> int:
    records = [json.loads(line) for line in MANIFEST.read_text(encoding="utf-8").splitlines() if line.strip()]
    before = len(records)

    for record in records:
        file = record["file"]
        if file.startswith(OLD_PREFIX) and not file.startswith(NEW_PREFIX):
            record["file"] = NEW_PREFIX + file[len(OLD_PREFIX) :]

    # One record per file on disk; later sessions overwrote earlier frames.
    last: dict[str, dict] = {}
    order: list[str] = []
    for record in records:
        file = record["file"]
        if file not in last:
            order.append(file)
        last[file] = record
    deduped = [last[file] for file in order]

    missing = [file for file in order if not Path(file).is_file()]
    if missing:
        print(f"error: {len(missing)} records have no file on disk, e.g. {missing[:5]}")
        return 1

    resized = 0
    for record in deduped:
        width, height = png_size(Path(record["file"]))
        if (record.get("width"), record.get("height")) != (width, height):
            record["width"], record["height"] = width, height
            resized += 1

    fd, tmp = tempfile.mkstemp(dir=".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            for record in deduped:
                handle.write(json.dumps(record) + "\n")
        os.replace(tmp, MANIFEST)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise

    print(f"records: {before} -> {len(deduped)} (paths repaired, {before - len(deduped)} stale duplicates dropped)")
    print(f"dimensions synced to PNG headers: {resized} records")
    print("all records point at existing files:", all(Path(r["file"]).is_file() for r in deduped))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
