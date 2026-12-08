# Proposal

## Why

YOLO training needs labeled frames, and labeling cannot start until a diverse, well-characterized corpus of game frames exists. `tools/collect_data.py` captures raw PNGs today, but with no deduplication or manifest, frames gathered now could not be reliably interpreted, audited, or split later — risking silent gaps that only surface as false positives after training. Stage 1 of this change narrows the scope to combat screenshots only; the other scenarios (including "empty screen" negatives) are collected by a follow-up change.

## What Changes

- Extend `tools/collect_data.py`:
  - **Fixed combat output**: every saved frame is written to `data/frames/combat/` — no scenario flag in stage 1, sequence numbers continuing from the highest existing file.
  - **Near-duplicate suppression**: skip saving frames that are (nearly) identical to the previous saved frame, so static scenes don't flood the corpus.
  - **Manifest**: an append-only JSONL manifest (`data/manifest.jsonl`) with one record per saved frame (filename, wall-clock timestamp, session, scenario, dimensions) — the provenance record for labeling, auditing, and deterministic train/val splitting.
  - **Robustness**: check `cv2.imwrite` results and report a final count summary.
- Collect the stage 1 corpus: **combat screenshots only** — run capture sessions until the manifest shows ≥ 150 `combat` frames. All other scenarios are deferred to a follow-up change.
- Keep the output layout ready for the subsequent labeling change (YOLO label files and dataset splitting are explicitly out of scope here).

## Capabilities

### New Capabilities

- `data-collection`: capturing game frames into a deduplicated, manifest-backed corpus suitable for downstream labeling and training.

### Modified Capabilities

(none — no existing specs in this project yet)

## Impact

- **Code**: `tools/collect_data.py` (CLI flags + save logic) plus a one-line recursive-glob fix in `tools/replay.py` so it keeps finding frames in the `data/frames/combat/` subdirectory; reuses `MssGrabber` and `load_config` as-is — no changes to `src/wowbot/` runtime modules.
- **Data**: new `data/` output layout (`data/frames/combat/…` + `data/manifest.jsonl`); already gitignored.
- **Depends on**: nothing from `add-yolo-foundations` (capture needs only mss + OpenCV) — the two changes are independent and can proceed in either order.
- **Out of scope**: labeling tooling/labels, dataset split, model training, `YoloDetector.detect()`, and collecting any non-combat scenario (follow-up change).
