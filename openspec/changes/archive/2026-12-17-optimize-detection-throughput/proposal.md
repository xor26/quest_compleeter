# Proposal

## Why

The live loop runs at about **2.5 fps** with the game running. The last tuning pass (archived `add-classification-and-gcd-gating`, task 6) measured ~8 fps, but that number does not hold in real play. At 2.5 fps a plate is seen every 400 ms, which is too slow to react to pulls and leaves the GCD gate waiting on perception instead of the cooldown.

Reading the loop shows several costs that grow with the 3440×1440 native capture and add up in the same thread, all competing with the game for the CPU:

- **Thread oversubscription.** PyTorch (YOLO on CPU) and onnxruntime (RapidOCR) each default to one thread per core, on top of the game's own threads. When an OCR read (~0.8 s of CPU) overlaps a YOLO inference, both slow down sharply.
- **PyTorch eager inference on CPU.** The `.pt` checkpoint runs through PyTorch eager mode. Exported runtimes (ONNX Runtime, OpenVINO) are usually 1.5–3× faster for the same YOLO graph on CPU.
- **Full-resolution capture at 60 Hz.** `MssGrabber` BitBlts the whole 3440×1440 monitor 60 times a second (~20 MB per frame) even though the consumer takes ~3 of those frames.
- **Full-resolution preview.** `draw_overlay` converts BGRA→BGR and draws on the full 3440×1440 frame *before* scaling it down to 1600 px, on every loop iteration.
- **OCR does more than it needs.** Each read runs RapidOCR's text *detection* model over a 2×-upscaled plate region, although the positions of the name line and the level badge relative to the bar are already known.

No per-stage timing exists beyond `detect_ms` (which lumps YOLO and classify together), so it is not known how the 400 ms splits. This change measures first, then removes the costs in order of expected payoff.

## What Changes

- **Per-stage timing**: the loop records capture age, preprocess, inference, classify, decide and preview separately; the HUD and the shutdown summary show them, together with p50/p95.
- **Offline benchmark**: a new `tools/bench_detection.py` runs the detector (any backend, any thread count, any `imgsz`) over saved frames upscaled to live resolution, optionally with synthetic CPU load, and prints a latency table. This makes every later step measurable without the game.
- **Thread budget**: new config keys cap PyTorch/ONNX Runtime threads for YOLO and for OCR, so the three CPU consumers (game, detector, OCR) do not oversubscribe the cores.
- **Exported inference backend**: `tools/export_model.py` exports `best.pt` to ONNX and OpenVINO at a fixed *rectangular* input that matches the capture aspect ratio (for example 960×416 instead of 960×960). `perception.yolo.model_path` may point at the exported model. The backend that wins the benchmark becomes the shipped default, but only if `validate_model.py` shows mAP50 within 0.01 of the `.pt` model.
- **Cheaper capture**: the grabber is paced to the consumer (no 60 Hz free run), can capture only the WoW window's client area, and the stubbed `bettercam` (DXGI) backend is implemented.
- **Cheaper preview**: scale the frame first, then draw boxes and the HUD on the small image.
- **Cheaper OCR**: recognition-only reads on two fixed sub-crops (name line, level badge) instead of detection+recognition over the whole plate region, kept only if the classification review shows no loss in name/level accuracy.

## Capabilities

### Modified Capabilities

- `perception`: YOLO detection may run an exported model; a new throughput requirement, a thread budget and per-stage timing.
- `preview`: rendering cost must not scale with capture resolution.

## Impact

- **Code**: `loop.py` (stage timing), `telemetry/metrics.py` (per-stage percentiles), `perception/yolo.py` (thread cap, BGR conversion, exported models), `perception/classify.py` (OCR threads, rec-only reads), `capture/grabber.py` (pacing, window region, bettercam), `capture/calibration.py` (client-rect lookup), `preview.py` (scale-then-draw), `config.py` + `configs/settings.yaml` (new keys).
- **New tools**: `tools/bench_detection.py`, `tools/export_model.py`.
- **Dependencies**: `yolo` extra gains `onnx`/`onnxruntime`, new optional `openvino` extra.
- **Acceptance**: loop ≥ **10 fps sustained** (p50) with the game running and OCR on, stretch goal 15 fps; mAP50 ≥ 0.97 on the validation split for whichever backend/size ships.
- **Out of scope**: retraining a smaller architecture or a model at a smaller `imgsz`. If the acceptance target is still missed after this change, that becomes a separate change (`retrain-compact-detector`), backed by this change's benchmark numbers.
