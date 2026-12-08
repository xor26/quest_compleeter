# Proposal

## Why

The YOLO path is already wired in code (factory branch, `YoloConfig`, `YoloDetector` stub) but the environment cannot run it: `ultralytics` is not installed and no inference has ever executed on this machine. Training a nameplate model and implementing `detect()` both depend on first proving the toolchain loads and runs on the local GPU.

## What Changes

- Install the existing `yolo` optional extra (`pip install -e ".[yolo]"`), pulling ultralytics and torch; verify CUDA is usable on the RTX 4060 Ti.
- Set `perception.yolo.device: cuda` in `configs/settings.yaml` (the pydantic schema default stays `cpu` so the config remains portable to machines without an NVIDIA GPU).
- Add `tools/smoke_yolo.py`: load a pretrained YOLO checkpoint, run inference on a single captured frame, print device + latency, and exit non-zero on any failure (missing dep, missing model file, CUDA unavailable when configured).
- **No change to `YoloDetector.detect()`** — it remains a stub returning `[]` until a dedicated detector change; no runtime behavior of the bot changes here.

## Capabilities

### New Capabilities

(none — pure environment/tooling setup; this change's `.openspec.yaml` sets `skip_specs: true`)

### Modified Capabilities

(none)

## Impact

- **Dependencies**: large one-time download (torch ~2.5 GB); only via the existing `[project.optional-dependencies] yolo` extra — base install unaffected.
- **Config**: `configs/settings.yaml` — `perception.yolo.device` value only.
- **New file**: `tools/smoke_yolo.py`.
- **Unblocks**: the subsequent model-training and `YoloDetector.detect()` implementation changes. Independent of `collect-training-frames` (capture needs only mss + OpenCV).
- **Out of scope**: detector logic, training, labeling, any input/safety behavior (dry-run untouched).
