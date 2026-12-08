# Tasks

## 1. Dependencies

- [x] 1.1 Install the `yolo` extra (`pip install -e ".[yolo]"`) and verify `python -c "import ultralytics, torch; print(ultralytics.__version__, torch.__version__, torch.cuda.is_available())"` prints `True` for CUDA; if `False`, reinstall torch from the cu121 wheel index (per design) and re-run the same check until it prints `True`.

## 2. Configuration

- [x] 2.1 Set `perception.yolo.device: cuda` in `configs/settings.yaml` and verify `python -c "from wowbot.config import load_config; print(load_config().perception.yolo.device)"` prints `cuda` while `python -m pytest -q` stays green.

## 3. Smoke test tool

- [x] 3.1 Implement `tools/smoke_yolo.py` (argparse `--config`, one frame from `MssGrabber`, inference with pretrained `yolov8n.pt`, print torch/CUDA versions + selected device + per-frame latency, non-zero exit on any failure) and verify `python tools/smoke_yolo.py` exits 0 and prints the `cuda` device with a latency in ms.
- [x] 3.2 Verify the fail-loudly path: run `python tools/smoke_yolo.py` with `CUDA_VISIBLE_DEVICES=""` in the environment and confirm it exits non-zero with a diagnostic naming the CUDA problem (no silent CPU fallback).
- [x] 3.3 Document the smoke command in `README.md` (Run section) and verify the documented command runs as written.

## 4. Integration checks

- [x] 4.1 Run the full gate twice — an online first run (checkpoint download) and an immediate second run (offline) — plus `python -m pytest -q` and `ruff check .`, and verify all three commands exit 0.

## Workflow follow-up

- Archive the change once implementation is verified and reviewed (`openspec archive add-yolo-foundations`), then confirm the archived result.
