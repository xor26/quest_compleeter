# Design

## Context

The YOLO wiring already exists: `make_detector` branches on `perception.detector: yolo`, `YoloConfig` carries `model_path`/`confidence`/`device`, and `YoloDetector` lazy-imports `ultralytics` in `_load()`. What's missing is the environment itself — `ultralytics` is not installed, no checkpoint exists, and no inference has run on this machine (RTX 4060 Ti, 8 GB). See proposal.md for motivation.

## Goals / Non-Goals

**Goals:**
- Prove the full toolchain (ultralytics + CUDA torch + a checkpoint + a real captured frame) works end-to-end on this machine, with a runnable, CI-friendly check.
- Point runtime config at the GPU without making the schema machine-specific.

**Non-Goals:**
- Implementing `YoloDetector.detect()` (stays a stub — separate change).
- Training or shipping a nameplate model (`models/nameplate.pt` does not exist yet).
- Labeling, data collection (owned by `collect-training-frames`).

## Decisions

1. **Install via the existing `[yolo]` extra, not base dependencies.**
   Base install stays light (README already documents the extra); torch (~2.5 GB) is only pulled for contributors who opt in. Alternative — moving torch to base deps — rejected: it would punish every install for a feature that is still a stub.

2. **`device: cuda` in `configs/settings.yaml`; pydantic default stays `cpu`.**
   The committed YAML targets this machine (which has the GPU); the schema default keeps the config loadable anywhere. Alternative — `device: auto` — rejected: silent device fallback hides exactly the failures this change exists to surface.

3. **Smoke test uses a pretrained COCO checkpoint (`yolov8n.pt`), not `models/nameplate.pt`.**
   The smoke test validates the *toolchain*; it must not depend on a model that only a later training change will produce. First run downloads the ~6 MB checkpoint automatically.

4. **Smoke test input = one frame from `MssGrabber`.**
   `mss` captures the desktop, not specifically the game — it works whether or not WoW is running. If no frame arrives within a short timeout, the test fails (rather than substituting a synthetic image), so capture regressions are also caught.

5. **Fail loudly, never fall back silently.**
   Missing dependency, checkpoint download/load failure, or `device: cuda` while `torch.cuda.is_available()` is false → non-zero exit with a diagnostic. A smoke test that quietly runs on CPU proves nothing about the GPU path.

6. **Script lives in `tools/`, mirroring `collect_data.py`/`replay.py`.**
   Standalone (`sys.path` shim + `argparse --config`), no changes to `src/wowbot/` — the product code path is untouched.

## Risks / Trade-offs

- [Torch wheel/CUDA mismatch on Windows] → smoke prints torch + CUDA versions and the selected device; if the default PyPI wheel lacks CUDA, fall back to the documented `--index-url https://download.pytorch.org/whl/cu121` install, recorded in the task list.
- [Large one-time download blocks contributors] → confined to the opt-in extra; base `pip install -e ".[dev]"` unaffected.
- [Checkpoint download needs network on first run] → one-time; after that the test is offline. Task verifies a second, offline run also passes.
- [Test could mask product-code regressions by only exercising ultralytics directly] → accepted for this change: `detect()` has no logic yet; the detector change will extend coverage to the real code path.
