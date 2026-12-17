# perception Specification

## Purpose

Turn captured frames into structured target information — where the targets are (detection) and what they are (reaction, name, level) — for the brain and the preview.

## Requirements

### Requirement: Detector selection
The perception layer SHALL select its detector from `perception.detector` in the configuration — the classical `nameplates` detector or the `yolo` neural detector — through one frame-in/targets-out interface, so everything downstream is detector-agnostic.

#### Scenario: YOLO configured
- **WHEN** `perception.detector` is `yolo` (the setting shipped in `configs/settings.yaml`)
- **THEN** detections come from the checkpoint at `perception.yolo.model_path` at the configured confidence and device, and no classical-detector code runs

#### Scenario: Unsupported detector named
- **WHEN** the configuration names a detector outside the supported set
- **THEN** configuration loading fails with a validation error at startup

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

### Requirement: Reaction classification
The classifier SHALL assign each target a reaction of `hostile`, `neutral`, `friendly`, or `unknown` from the dominant hue of the colored fill inside the detected bar, using hue bands established from the reference screenshots in `frames/reference/`: red → `hostile`, olive/yellow → `neutral`, green or blue → `friendly`.

#### Scenario: Foe bar
- **WHEN** the bar's fill hue falls in the hostile band (as in `frames/reference/foe.png`)
- **THEN** the target's reaction is `hostile`

#### Scenario: Friend bars
- **WHEN** the bar is green or blue (as in `frames/reference/friend2.png` and `frames/reference/friend.png`)
- **THEN** the target's reaction is `friendly`

#### Scenario: Inconclusive bar
- **WHEN** too little colored fill is present to read a hue (for example an almost-empty bar)
- **THEN** the reaction is `unknown` rather than a guess

#### Scenario: Plate border and background
- **WHEN** the detected box includes the plate's gold bar border, level badge, name line, or a colored background whose hues fall in other bands
- **THEN** the reaction is still read from the bar fill alone (not from those surrounding pixels)

### Requirement: Name and level extraction
The classifier SHALL read each target's name and level from the plate region — the name line directly above the bar and the level badge at the bar's right end — parsing a standalone 1–2 digit token as the level and the remaining words as the name; fields that cannot be read SHALL remain unset rather than guessed.

#### Scenario: Readable plate
- **WHEN** OCR of the plate region yields a name and a level token
- **THEN** the target carries both (for example name `Stormscale Myrmidon`, level `18`)

#### Scenario: OCR unavailable or unreadable
- **WHEN** the OCR extra is not installed or the text cannot be parsed
- **THEN** name and level stay unset while the reaction is still assigned from the bar color

#### Scenario: OCR disabled by configuration
- **WHEN** `perception.ocr` is false
- **THEN** no OCR worker is started, names and levels stay unset, and reactions are still assigned from the bar color every frame

#### Scenario: OCR engine preloaded
- **WHEN** OCR is enabled (the shipped default) and the loop starts
- **THEN** the one-time engine load is paid before capture begins, so the first frames still assign reactions without a multi-second stall

### Requirement: Non-blocking classification reads
OCR SHALL run outside the loop's per-frame path: `classify()` returns after assigning reactions and copying any already-read names, with at most one OCR read in flight at a time.

#### Scenario: Slow OCR
- **WHEN** an OCR read is still running (or the engine is still loading) when the next frame arrives
- **THEN** `classify()` returns without waiting for it, and that target's name stays unset until the read completes on a later pass

### Requirement: Bounded reads per plate position
The classifier SHALL bound OCR to a small number of attempts per plate position (the quantized center of the detected box), so an unreadable plate stops costing OCR while a plate at a position with no cached read is read again.

#### Scenario: Persistently unreadable plate
- **WHEN** parsing fails repeatedly for the same plate position
- **THEN** after the attempt budget no further OCR runs for that position

#### Scenario: New position
- **WHEN** a plate appears at a position that has no cached read (a new plate, or one that moved far enough to leave its cache entry's grace period)
- **THEN** OCR is attempted again for it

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
