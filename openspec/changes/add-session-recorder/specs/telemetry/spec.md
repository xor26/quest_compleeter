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
`tools/replay.py --session` SHALL re-run the brain over a recorded session, fed each tick's recorded targets and bridge reading at the recorded clock time, and SHALL report every recorded action with no replayed action of the same key within `--tolerance` seconds, and every replayed action with no recorded match.

#### Scenario: Behaviour change detected
- **WHEN** a session recorded before a rotation change is replayed after it
- **THEN** the tool lists the ticks whose actions differ

#### Scenario: Same code, same decisions
- **WHEN** a session is replayed with the code and settings it was recorded with
- **THEN** the tool reports no differences, even though the GCD pad is random

### Requirement: Perception replay
With `--perception`, `tools/replay.py` SHALL re-run the detector and reaction classifier on the saved frames, give the brain those targets on those ticks, and report the frames whose hostile-target count differs from the recording.

#### Scenario: Detector change
- **WHEN** a session is replayed with `--perception` after a detector change that misses a plate
- **THEN** the tool lists that frame with the recorded and replayed hostile counts

### Requirement: Bridge reading in the record
Each decision record SHALL contain the bridge status and the decoded player state of that tick (or none), so a replay can feed the brain the same game state without the strip.

#### Scenario: Bridge offline tick
- **WHEN** the bridge had no reading on a tick
- **THEN** the record holds the status and no player state, and the replayed brain sees no reading on that tick
