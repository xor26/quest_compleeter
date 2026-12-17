# Design

## Context

Live setup: WoW 3.3.5a client on the operator's own server, 3440×1440 monitor, windowed/borderless, game holding the GPU at ~99 %. YOLO therefore runs on CPU (`device: cpu`, `imgsz: 960`). Loop today, all on one thread except capture and OCR:

```
capture thread:  BitBlt 3440x1440 @60 Hz ──► latest slot
loop thread:     latest ─► YOLO predict (torch eager, all cores) ─► classify (hue + submit OCR)
                 ─► brain ─► draw_overlay at full res ─► resize to 1600 ─► imshow
OCR thread:      RapidOCR det+rec on 2x upscaled crop (onnxruntime, all cores), every 3 s
```

Measured live: ~2.5 fps. Offline measurements from the previous change: YOLO CPU @960 ≈ 80–100 ms, OCR read ≈ 0.8 s with the game running. These don't add up to 400 ms on their own. The gap points to contention (threads), work outside `detect_ms` (capture, preview), or both. Hence measure first.

## Goals / Non-Goals

**Goals:**
- ≥ 10 fps sustained loop rate (p50 over 60 s of live play), OCR on, game running; stretch 15 fps.
- Detection accuracy preserved: mAP50 ≥ 0.97 on the val split for the shipped backend/input size.
- Every optimisation is justified by a before/after number from the benchmark or the live stage timings.

**Non-Goals:**
- New model architecture or retraining (separate change if needed).
- GPU inference while the game saturates the GPU. `device: cuda` stays a supported option, not the default.
- Changing what perception outputs (targets, reactions, names stay identical).

## Decisions

1. **Measure before optimising: per-stage timings plus an offline benchmark.**
   `LatencyTracker` gains named stages (`capture_age`, `preprocess`, `infer`, `classify`, `decide`, `preview`) with rolling p50/p95. `YoloDetector` reports its own preprocess/infer/postprocess split (ultralytics exposes `result.speed`). The HUD shows a compact line (`infer 92 | cls 3 | prev 18 | age 40 ms`) and the shutdown summary prints the full table. `tools/bench_detection.py` replays frames from `frames/source/` upscaled to the live resolution (`--size 3440x1440`), takes `--backend/--imgsz/--threads`, and optionally runs `--load N` busy-loop processes to imitate the game. The tasks are ordered so each step is benchmarked before the next starts. Alternative considered: just profile once with py-spy. Rejected because it gives one snapshot, and the benchmark stays useful for every future perception change.

2. **Explicit thread budget for the detector and OCR.**
   New keys `perception.yolo.threads` (default 4) and `perception.ocr_threads` (default 1). `YoloDetector` calls `torch.set_num_threads` (torch backend) or passes `intra_op_num_threads` / OpenVINO `INFERENCE_NUM_THREADS` (exported backends). RapidOCR receives `intra_op_num_threads` for its onnxruntime sessions. Defaults are set from the benchmark on the operator's CPU, not guessed. Rationale: with the game, torch and onnxruntime each spawning one thread per core, the OS time-slices ~3× more runnable threads than cores. That is a common cause of a 2–4× slowdown and the cheapest fix available. OCR is paced to one read every 3 s, so a single thread is enough.
   *Amended after the operator-PC sweep (task 2.2): `perception.yolo.threads` default 4 → **8** — with the shipped ONNX export under load, 8 threads gave the best p50 (73 ms vs 94 ms at 4, 108 ms at 12); OpenVINO's own best stayed at 4.*

3. **Export to a fixed rectangular input; choose ONNX Runtime vs OpenVINO by benchmark.**
   `tools/export_model.py` runs `YOLO("best.pt").export(format="onnx"|"openvino", imgsz=(H, W))` with `(H, W)` = capture aspect rounded to stride 32 (3440×1440 at width 960 → 960×416, i.e. 43 % of the pixels of a square 960×960). The exported file loads through the same `ultralytics.YOLO(path)` call, so `YoloDetector` keeps one code path. The detector must pass the matching `imgsz` and refuse a mismatched config with a clear startup error. `validate_model.py` runs on the exported model and must report mAP50 within 0.01 of `best.pt`. OpenVINO is usually fastest on Intel CPUs and ONNX Runtime is the portable choice; the benchmark on the operator's machine decides the default. INT8 quantisation (OpenVINO NNCF, calibrated on `frames/source/`) is an optional last step under the same mAP gate. Alternatives considered: TensorRT/DirectML on GPU, rejected because the game owns the GPU; writing our own ONNX postprocessing, rejected because ultralytics already handles exported models and NMS.
   *Amended during implementation:* (a) exported models run through our own thin runtime (`perception/runtime.py`: letterbox → session → decode + `cv2.dnn.NMSBoxes`), not through `ultralytics.YOLO(path)`. Ultralytics creates its ONNX Runtime / OpenVINO sessions with default options, so the thread budget (decision 2) could not be applied, and it imports torch even for exported models. Parity against ultralytics on a trained stand-in model: same boxes within 1 px, identical confidences. (b) `tools/export_model.py` exports *dynamic* shapes by default. ultralytics' validator scores exported models at a square size, which a fixed 416×960 model cannot run; a dynamic model is validated at its square size and run live at the rectangle (OpenVINO reshapes and compiles once per input shape). `--static` remains available, and the detector rejects a mismatched `imgsz`. (c) `perception.yolo.imgsz` as an int now means the long-side size, with the short side following the frame aspect rounded to stride 32. That is what ultralytics' own predict does, so `.pt` and exported models see the same 960×416 input.

4. **Capture paced to demand and restricted to the game window.**
   (a) The grabber's `target_fps` default drops from 60 to 20 (≥ 2× the loop target), so idle BitBlts stop eating a core. (b) A new `capture.region: window` resolves the client rect of `window.title` via `calibration.find_window` at start-up, then re-checks it every few seconds, and captures only that rect (no taskbar, no second monitor bleed). (c) `BettercamGrabber` is implemented (DXGI desktop duplication, which copies on the GPU and costs far less CPU than BitBlt at this resolution). It is selected with `capture.backend: bettercam` and becomes the default only if the benchmark/live timings show it is cheaper and it captures the game reliably in borderless mode. The latest-frame-slot contract stays the same. Alternative considered: capture on demand from the loop thread. Rejected because it serialises capture latency into every frame.

5. **Preview scales first, then draws.**
   `PreviewWindow.show` resizes the BGRA frame to display width (INTER_AREA, or INTER_NEAREST if the benchmark shows AREA still costs > 5 ms) and converts the small image. `draw_overlay` takes a `scale` factor and scales boxes and font sizes. The overlay content and colours are unchanged; only where the drawing happens moves. The preview may also be capped at a configurable `preview.fps` (default 15) so it never runs more often than useful. Tests: `draw_overlay` with a scale draws boxes at scaled coordinates; label text is unchanged.

6. **OCR becomes recognition-only on two known sub-crops (gated by accuracy).**
   The plate geometry is fixed: the name line sits directly above the bar, the level badge at the bar's right end. Instead of the det+rec pipeline over a 2.2w × 4h region, cut two small strips (name: `x ∈ [x−0.3w, x+1.3w]`, `y ∈ [y−1.4h, y]`; badge: right end of the bar) and run RapidOCR recognition only (`use_det=False`, `use_cls=False`). Detection is the heavier of the two models, so this should cut a read from ~0.8 s to well under 0.2 s. It ships only if `tools/review_classification.py` shows name and level accuracy at least equal to det+rec on the same frames, plus the four `frames/reference/` plates. Otherwise the current pipeline stays and only the thread cap (decision 2) applies. Exact strip offsets are tuned against the review tool and kept as named constants in `classify.py`.
   *Amended during implementation:* measuring the OCR read showed the main cost elsewhere. RapidOCR's text detector defaults to `limit_type: min, limit_side_len: 736`, which enlarges the already 2×-upscaled plate crop by another ~2.3× before detection. A third mode, `fast`, keeps the det+rec pipeline but limits the detector by the *long* side (no extra enlargement) and skips the 180° angle classifier. On a synthetic live-scale plate it reads the same text in 32 ms instead of 381 ms (benchmark p50, 1 thread). `perception.ocr_mode: full | fast | rec` (default `full`) lets the operator A/B the modes with the review tool. `rec` stays experimental: with unconfirmed strip offsets it misread one letter on the synthetic plate.

7. **Lean frame handoff.**
   `YoloDetector` converts BGRA→BGR with `cv2.cvtColor` into a contiguous array (the current `frame[:, :, :3]` view forces ultralytics to copy and stride-walk). Where the backend allows, the frame is resized to the model's input width once in our code with INTER_AREA. Small wins, but they are free and are measured by the same benchmark.

8. **Pipelining stays out unless the numbers ask for it.**
   Running inference on its own thread would overlap preview/classify with the next inference. That is only worth its complexity if, after decisions 2–7, non-inference stages still take > 25 % of the frame time. Task 6.2 checks that and either closes the point or adds the inference thread.

## Risks / Trade-offs

- [Exported model differs numerically] → mAP gate in `validate_model.py`, plus the reference-plate acceptance test runs on the exported model.
- [Fixed rectangular input breaks on a different monitor aspect] → the detector validates `imgsz` against the model input at start-up and fails loudly. `export_model.py` takes the target size as an argument, so re-exporting for another monitor is one command.
- [bettercam unreliable with this client] → mss stays the fallback backend and the default until bettercam is proven live.
- [Too few threads slows inference when the game is idle] → defaults come from the benchmark under synthetic load. Both keys are documented in the README performance section.
- [Rec-only OCR misreads] → accuracy-gated (decision 6). Unreadable fields stay unset as before, never guessed.

## Migration Plan

Additive and config-driven. `best.pt` keeps working with no config change; the new keys have defaults. Switching to an exported model means changing `model_path` and `imgsz` in `configs/settings.yaml`. The README performance section is rewritten with the new measured numbers.

## Open Questions

- Operator's CPU model and core count: decides OpenVINO vs ONNX Runtime and the thread defaults (answered by running the benchmark).
- Does the 3.3.5a client in borderless mode work with DXGI duplication on the operator's setup? (Answered in task 4.3.)
