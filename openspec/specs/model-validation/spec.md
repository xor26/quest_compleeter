# model-validation Specification

## Purpose

Produce offline evidence that a checkpoint is fit for live use before the bot trusts it.

## Requirements

### Requirement: Validation metrics
The validation tool SHALL run the model's validation on the labeled dataset split and report precision, recall, mAP50, and mAP50-95, and SHALL support an overlay-only mode that skips the metrics run.

#### Scenario: Default run
- **WHEN** the tool runs with default arguments
- **THEN** the four metrics are printed and the review page is written

#### Scenario: Overlay only
- **WHEN** `--skip-metrics` is passed
- **THEN** no validation run occurs and the review page is still written

### Requirement: Overlay review
The tool SHALL write a single self-contained HTML page — images embedded, no external references — showing ground-truth boxes in green beside model predictions in red on evenly spaced samples of the chosen split.

#### Scenario: Sampled frames
- **WHEN** the tool builds a review
- **THEN** the page contains the requested number of evenly spaced frames, including frames with no detections

### Requirement: Same code path as the bot
Overlay predictions SHALL be produced by the same detector class the live loop uses, with model, confidence, and device supplied by tool flags, so the review reflects what the bot would see.

#### Scenario: Model under test
- **WHEN** `--model` names a checkpoint
- **THEN** that checkpoint runs through the bot's own detector class for the overlay

### Requirement: Clean runs
The tool SHALL remove the temporary validation run directory it creates, leaving no `runs/` artifacts behind.

#### Scenario: After a run
- **WHEN** the metrics run completes or is skipped
- **THEN** no `runs/` directory remains in the working tree
