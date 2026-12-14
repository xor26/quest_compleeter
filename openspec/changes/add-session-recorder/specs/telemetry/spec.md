# Spec Delta

## ADDED Requirements

### Requirement: Session recording
When telemetry is enabled, the loop SHALL record each session to its own folder containing sampled frames and one decision record per loop tick with the timestamp, the targets, the brain state, the action (if any) and per-stage timings.

#### Scenario: Action recorded with its frame
- **WHEN** the brain emits an action during a recorded session
- **THEN** the frame that led to it is saved and its decision record names the action and that frame file

### Requirement: Recording never blocks the loop
Frame encoding and writing SHALL happen off the loop thread with a bounded queue; when the queue is full, frames SHALL be dropped and counted instead of waiting.

#### Scenario: Slow disk
- **WHEN** the disk cannot keep up with the recording rate
- **THEN** the loop rate is unchanged and the session summary reports the number of dropped frames

### Requirement: Session size cap
The recorder SHALL stop writing frames once a session reaches `telemetry.max_session_mb`, while continuing to write decision records.

#### Scenario: Cap reached
- **WHEN** a session's frames reach the size cap
- **THEN** no further frames are written and decision records continue

### Requirement: Session replay
`tools/replay.py` SHALL re-run perception and the brain over a recorded session and report each tick where the replayed decision differs from the recorded one.

#### Scenario: Behaviour change detected
- **WHEN** a session recorded before a rotation change is replayed after it
- **THEN** the tool lists the ticks whose actions differ
