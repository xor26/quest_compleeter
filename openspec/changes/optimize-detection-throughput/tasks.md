# Tasks

## 1. Measure

- [x] 1.1 Extend `LatencyTracker` with named stages and rolling p50/p95; time `capture_age`, `preprocess`, `infer`, `classify`, `decide`, `preview` in `loop.py`; HUD stage line; full table in `log_summary()`. Unit-test the percentile math with fixed samples.
- [x] 1.2 Create `tools/bench_detection.py`: frames from `frames/source/` upscaled to `--size` (default 3440x1440), `--backend`, `--imgsz`, `--threads`, `--load N` synthetic CPU busy-processes; prints p50/p95 per stage and fps. *Also takes `--ocr full,fast,rec` to time OCR reads on detected plates.*
- [ ] 1.3 Baseline: record live stage timings (60 s, dry-run, OCR on) and the benchmark with `--load` matching the game's CPU use. Write the numbers into this task as the baseline. *Offline stand-in baseline (Linux, 20 cores, 16 busy processes, YOLOv8n-size model trained on synthetic plates, 3440×1440 → 960×416): PyTorch `.pt` p50 250–930 ms, p95 0.7–2.3 s (0.8–3 fps); idle machine 31 ms. This reproduces the live ~2.5 fps symptom. Still needs the operator's live 60 s run and a benchmark run on their PC.*

## 2. Thread budget

- [x] 2.1 Add `perception.yolo.threads` and `perception.ocr_threads` to `config.py` and `settings.yaml`; apply them in `YoloDetector` (torch `set_num_threads` / runtime session options) and in the RapidOCR engine options. Tests: config validation and that the detector passes the thread count to its backend (mocked).
- [ ] 2.2 Sweep thread counts with the benchmark under load; set defaults from the best result; record before/after. *Stand-in sweep under load, ONNX Runtime: 1 → 169 ms, 2 → 69 ms, 4 → 46 ms, 8 → 85 ms (more threads is slower under contention); OpenVINO: 1 → 86 ms, 4 → 28 ms, all → 35 ms. Default set to 4; re-sweep on the operator's CPU.*

## 3. Exported backend

- [x] 3.1 Create `tools/export_model.py` (ONNX + OpenVINO, `--imgsz HxW` defaulting to capture aspect rounded to stride 32, optional `--int8` with calibration frames from `frames/source/`). *Dynamic shapes by default (see design amendment), `--static --imgsz HxW` optional; tested end to end on the stand-in model.*
- [x] 3.2 `YoloDetector`: contiguous BGRA→BGR via `cv2.cvtColor`; read the exported model's input size and fail at start-up on an `imgsz` mismatch. Tests with a fake model for the mismatch error and the conversion. *Plus `perception/runtime.py` for exported models (thread budget, rect input); parity with ultralytics within 1 px.*
- [ ] 3.3 Run `tools/validate_model.py` on each exported variant; reject any with mAP50 more than 0.01 below `best.pt` (record the table here). *Stand-in model: `.pt` / `.onnx` / OpenVINO all mAP50 0.990 via `validate_model.py --device cpu`. Needs a run on `best.pt` with the real val split.*
- [ ] 3.4 Benchmark the surviving variants under load; switch `settings.yaml` to the winner; add `openvino` extra / `onnxruntime` to `yolo` extra in `pyproject.toml` as needed. *Extras added (`yolo` + onnxruntime, `openvino`, `export`); `settings.yaml` documents the switch. The switch itself waits for the export of the real `best.pt` on the operator's PC.*

## 4. Capture

- [ ] 4.1 Lower the default `capture.target_fps` to 20; measure the CPU time saved by the capture thread. *Default lowered (config, settings.yaml, pacing test); CPU saving to be measured live on Windows.*
- [x] 4.2 Add `capture.region: window` (client rect of `window.title` via `calibration.find_window`, re-checked every few seconds); tests for region resolution with a mocked window lookup. *Also fixed `calibration.client_rect`, which returned window-relative (0, 0, w, h) despite its docstring; it now uses `ClientToScreen` and sets DPI awareness.*
- [ ] 4.3 Implement `BettercamGrabber` with the same latest-frame contract; live test in borderless mode; make it the default only if it is cheaper and reliable. *Implemented (shared thread/pacing base with mss, monitor-relative region mapping unit-tested); live test on Windows pending, mss stays the default.*

## 5. Preview and OCR

- [x] 5.1 Scale-then-draw in `PreviewWindow.show` / `draw_overlay(scale=...)`; `preview.fps` cap; update `tests/test_preview.py` (scaled coordinates, unchanged labels).
- [ ] 5.2 Recognition-only OCR on name/badge strips behind a constant flag; compare name/level accuracy with `tools/review_classification.py` against det+rec on the same frames and on `frames/reference/`; keep rec-only only if it is at least as accurate; record read time before/after. *Implemented as `ocr_mode: full | fast | rec` with `ocr_threads`. Synthetic plate, 1 thread: full 381 ms, fast 32 ms, rec 36 ms (rec misread one letter with the current strip guess). Accuracy check against real frames and `frames/reference/` is pending on the operator's machine; default stays `full`.*

## 6. Verify

- [ ] 6.1 Live run: 60 s dry-run with OCR on; the median loop rate is ≥ 10 fps; record the final stage table next to the baseline from 1.3.
- [ ] 6.2 If non-inference stages are still > 25 % of the frame time, add a dedicated inference thread (design decision 8); otherwise note why it was skipped.
- [ ] 6.3 If 10 fps is still not reached, write the `retrain-compact-detector` proposal using the benchmark numbers.
- [x] 6.4 Update the README performance section with the measured numbers; `pytest -q`, `ruff check .`, `openspec change validate optimize-detection-throughput` all pass. *README performance section rewritten with the stand-in numbers; 101 passed / 4 skipped (reference frames absent here), ruff clean, strict validate passes. Final numbers to be refreshed after 6.1.*
