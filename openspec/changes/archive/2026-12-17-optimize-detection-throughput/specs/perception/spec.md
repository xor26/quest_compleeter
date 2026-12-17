# Spec Delta

## MODIFIED Requirements

### Requirement: YOLO detection
The YOLO detector SHALL run the configured model once per frame and return one target per detected nameplate with a pixel-space bounding box and a confidence, accepting the BGRA frames the grabber produces. The configured model MAY be the PyTorch checkpoint or a model exported from it (ONNX or OpenVINO); an exported model with a fixed input size SHALL be run at that size, and a configured `imgsz` that does not match it SHALL fail at start-up with an error naming both sizes.

#### Scenario: Nameplate in frame
- **WHEN** a frame contains a nameplate at or above the configured confidence
- **THEN** a target is returned whose box covers that plate

#### Scenario: No nameplates
- **WHEN** no nameplate is visible in the frame
- **THEN** an empty target list is returned and no error is raised

#### Scenario: Exported model configured
- **WHEN** `perception.yolo.model_path` points at an exported ONNX or OpenVINO model
- **THEN** detections are returned in the same pixel-space format as with the PyTorch checkpoint

#### Scenario: Input size mismatch
- **WHEN** the exported model's fixed input size differs from `perception.yolo.imgsz`
- **THEN** start-up fails with an error naming the model's input size and the configured size

## ADDED Requirements

### Requirement: Detection throughput
With the game running, OCR enabled and the shipped configuration, the perception loop SHALL sustain at least 10 frames per second (median over 60 s of live play), and the shipped detector SHALL score mAP50 of at least 0.97 on the validation split.

#### Scenario: Live play
- **WHEN** the bot runs in dry-run with preview for 60 s while the operator plays
- **THEN** the shutdown summary reports a median loop rate of at least 10 fps

#### Scenario: Accuracy preserved
- **WHEN** `tools/validate_model.py` runs on the shipped model and input size
- **THEN** it reports mAP50 of at least 0.97

### Requirement: Inference thread budget
The detector and the OCR engine SHALL each limit their compute threads to configured counts (`perception.yolo.threads`, `perception.ocr_threads`), so that they do not oversubscribe the CPU the game is using.

#### Scenario: Thread caps applied
- **WHEN** the loop starts with `perception.yolo.threads: 4` and `perception.ocr_threads: 1`
- **THEN** the detector runtime is configured with 4 intra-op threads and the OCR runtime with 1

### Requirement: Per-stage latency reporting
The loop SHALL time capture age, preprocessing, inference, classification, decision and preview separately, keep rolling median and 95th-percentile values per stage, show a compact per-stage line in the preview HUD, and log the full table on shutdown.

#### Scenario: Shutdown summary
- **WHEN** the loop stops
- **THEN** the log contains, for every stage, its median and 95th-percentile latency in milliseconds and the overall loop rate

#### Scenario: Slow stage visible live
- **WHEN** one stage dominates the frame time
- **THEN** the HUD's stage line shows that stage with the largest value
