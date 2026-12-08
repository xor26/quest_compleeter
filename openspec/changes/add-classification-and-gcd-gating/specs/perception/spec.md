# Spec Delta

## Purpose

Turn captured frames into structured target information — where the targets are (detection) and what they are (reaction, name, level) — for the brain and the preview.

## ADDED Requirements

### Requirement: Detector selection
The perception layer SHALL select its detector from `perception.detector` in the configuration — the classical `nameplates` detector or the `yolo` neural detector — through one frame-in/targets-out interface, so everything downstream is detector-agnostic.

#### Scenario: YOLO configured
- **WHEN** `perception.detector` is `yolo` (the setting shipped in `configs/settings.yaml`)
- **THEN** detections come from the checkpoint at `perception.yolo.model_path` at the configured confidence and device, and no classical-detector code runs

#### Scenario: Unsupported detector named
- **WHEN** the configuration names a detector outside the supported set
- **THEN** configuration loading fails with a validation error at startup

### Requirement: YOLO detection
The YOLO detector SHALL run the configured checkpoint once per frame and return one target per detected nameplate with a pixel-space bounding box and a confidence, accepting the BGRA frames the grabber produces.

#### Scenario: Nameplate in frame
- **WHEN** a frame contains a nameplate at or above the configured confidence
- **THEN** a target is returned whose box covers that plate

#### Scenario: No nameplates
- **WHEN** no nameplate is visible in the frame
- **THEN** an empty target list is returned and no error is raised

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

### Requirement: Name and level extraction
The classifier SHALL read each target's name and level from the plate region — the name line directly above the bar and the level badge at the bar's right end — parsing a standalone 1–2 digit token as the level and the remaining words as the name; fields that cannot be read SHALL remain unset rather than guessed.

#### Scenario: Readable plate
- **WHEN** OCR of the plate region yields a name and a level token
- **THEN** the target carries both (for example name `Stormscale Myrmidon`, level `18`)

#### Scenario: OCR unavailable or unreadable
- **WHEN** the OCR extra is not installed or the text cannot be parsed
- **THEN** name and level stay unset while the reaction is still assigned from the bar color

### Requirement: Bounded reads per track
The classifier SHALL bound OCR to a small number of attempts per track identity, so an unreadable plate stops costing OCR while a plate under a new track identity is read again.

#### Scenario: Persistently unreadable plate
- **WHEN** parsing fails repeatedly for the same track id
- **THEN** after the attempt budget no further OCR runs for that track

#### Scenario: New identity
- **WHEN** a plate appears under a new track id
- **THEN** OCR is attempted again for it
