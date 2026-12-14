# safety Specification

## Purpose

Keep the operator in control of live input: input starts paused and is armed by hand, global hotkeys pause or kill it, held keys are always released, and runtime, action-rate and stale-capture limits stop the bot when nobody is watching.

## Requirements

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
In live mode, the loop SHALL stop when more than `safety.max_actions_per_min` keypresses are sent within any 60-second window, or when capture produces no new frame for `safety.stale_capture_s` seconds. In dry-run no input is sent, so a stale capture only keeps the preview waiting.

#### Scenario: Runaway actions
- **WHEN** the brain emits actions faster than the configured limit
- **THEN** input stops and the loop exits with a log line naming the limit

#### Scenario: Frozen capture
- **WHEN** no new frame arrives for `safety.stale_capture_s` seconds in live mode
- **THEN** all held keys are released and the loop exits with a log line naming the limit

### Requirement: Non-blocking key holds
The input controller SHALL press a key and schedule its release without blocking the loop thread, SHALL track every key it holds, and SHALL release all held keys as soon as input is paused or stopped, from whichever thread caused it.

#### Scenario: Long hold
- **WHEN** the brain asks for a 500 ms key hold
- **THEN** the loop continues processing frames during the hold and the key is released after 500 ms

### Requirement: Live arming
With `--live`, input SHALL start paused, the loop SHALL log the active safety limits, and input SHALL be armed only by pressing the pause hotkey. If the global hotkey listener cannot start, or the game process runs elevated while the bot does not, live input SHALL be refused for the session and the bot SHALL run as dry-run.

#### Scenario: Live start
- **WHEN** the bot starts with `--live`
- **THEN** the HUD shows `PAUSED` and no key is sent until the operator presses the pause hotkey

#### Scenario: Hotkeys unavailable
- **WHEN** the global hotkey listener fails to start in live mode
- **THEN** an error is logged and the session runs as dry-run
