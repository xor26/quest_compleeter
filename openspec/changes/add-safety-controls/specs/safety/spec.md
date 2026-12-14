# Spec Delta

## ADDED Requirements

### Requirement: Kill hotkey
The bot SHALL listen globally for `safety.kill_hotkey` and, when it is pressed, SHALL release all held keys, suppress all further input, and stop the loop, regardless of which window has focus.

#### Scenario: Kill while game focused
- **WHEN** the operator presses the kill hotkey while the game window is focused and the bot is live
- **THEN** no further keypress is sent and the process exits within one second

### Requirement: Pause hotkey
The bot SHALL toggle input suppression when `safety.pause_hotkey` is pressed, keeping capture, perception and preview running, and the preview HUD SHALL show `PAUSED` while input is suppressed.

#### Scenario: Pause and resume
- **WHEN** the operator presses the pause hotkey twice
- **THEN** input is suppressed after the first press and allowed again after the second

### Requirement: Runtime cap
The loop SHALL stop after `safety.max_runtime_min` minutes of running.

#### Scenario: Cap reached
- **WHEN** the configured runtime elapses
- **THEN** all held keys are released and the loop exits with a log line naming the cap

### Requirement: Keys released on exit
The input controller SHALL release every key it pressed and has not yet released on any exit path, including exceptions.

#### Scenario: Crash mid-press
- **WHEN** an exception ends the loop while a key is held
- **THEN** that key is released before the process exits

### Requirement: Anomaly stops
The loop SHALL stop when more than `safety.max_actions_per_min` actions are emitted within a minute, or when capture produces no new frame for `safety.stale_capture_s` seconds.

#### Scenario: Runaway actions
- **WHEN** the brain emits actions faster than the configured limit
- **THEN** input stops and the loop exits with a log line naming the limit
