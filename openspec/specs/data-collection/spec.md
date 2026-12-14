# data-collection Specification

## Purpose

Capture game frames into a structured, provenance-tracked corpus so downstream labeling and YOLO training can rely on complete, non-redundant, and auditable data.

## Requirements

### Requirement: Fixed combat output
The capture tool SHALL write every saved frame to the `source/` directory inside its output root (default `frames/source/`), keeping raw captures in one clearly delimited place next to the `preview/` and `labeled/` trees, with no scenario flag required to run the tool.

#### Scenario: Normal capture
- **WHEN** the tool runs and saves frames with default arguments
- **THEN** saved frames appear only under `frames/source/` and nowhere else in the output root

#### Scenario: Legacy frames untouched
- **WHEN** pre-existing files already sit in the output directory
- **THEN** they are neither overwritten nor moved; new frames continue from the highest existing sequence number

### Requirement: Near-duplicate suppression
The tool SHALL NOT save a frame that is visually near-identical to the previously saved frame of the same session, so static scenes do not flood the corpus.

#### Scenario: Static scene
- **WHEN** the screen content does not change between sampling intervals
- **THEN** only the first frame of the static run is saved and subsequent identical samples are counted as skipped

#### Scenario: Scene change resumes saving
- **WHEN** the screen content changes after a static run
- **THEN** the changed frame is saved and the skipped counter stops incrementing for it

### Requirement: Frame manifest
The tool SHALL record one append-only JSONL manifest entry per saved frame, written to `manifest.jsonl` in the parent directory of the output root (the project root for the default output), containing the frame's project-root-relative path, wall-clock timestamp, session identifier, and pixel dimensions — appended at the moment the frame is verified on disk.

#### Scenario: Completed session
- **WHEN** a session saves N frames
- **THEN** the manifest contains N new entries, each naming a file that exists on disk with matching dimensions

#### Scenario: Interrupted session
- **WHEN** the user interrupts a running capture session
- **THEN** the manifest still contains entries for every frame saved before the interruption

### Requirement: Save integrity and reporting
The tool SHALL verify each frame was written successfully, never overwrite an existing frame, and on exit report counts of saved, duplicate-skipped, and failed frames.

#### Scenario: Normal completion
- **WHEN** a capture session ends (duration reached or interrupted)
- **THEN** the tool prints saved, skipped, and failed counts and exits zero when at least the write path was usable

#### Scenario: Unwritable output directory
- **WHEN** frames cannot be written to the output location
- **THEN** the tool exits with a non-zero status and an error naming the failing path
