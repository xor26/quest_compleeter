# preview Specification

## Purpose

Show the operator, live, what the bot sees and what it would do, so perception and decisions can be trusted without guesswork.

## Requirements

### Requirement: Annotated live view
The preview SHALL display the newest captured frame in a window titled `QuestCompleeter`, drawing each classified target as a box colored by reaction and labeled with its name, level, and reaction — rendered as `foe`, `friend`, or `neutral` — omitting fields that are unset.

#### Scenario: Classified target
- **WHEN** a plate reads name `Stormscale Myrmidon`, level 18, reaction hostile
- **THEN** its box is labeled `Stormscale Myrmidon Lv18 foe` and drawn in the hostile color

#### Scenario: Partial information
- **WHEN** the name or level could not be read
- **THEN** the label carries only the available fields (for example `Lv18 foe`)

### Requirement: Status HUD
The preview SHALL overlay a status strip with loop FPS, detection latency, live target count, brain state, and the key that would be pressed, together with a persistent dry-run/live indicator — green while input is suppressed, red while input is being sent.

#### Scenario: Dry-run
- **WHEN** the bot runs without `--live`
- **THEN** the strip shows the dry-run indicator and no listed key is ever sent

#### Scenario: Live mode
- **WHEN** the bot runs with `--live`
- **THEN** the strip shows the live indicator

### Requirement: Stopping
Pressing `q` or `ESC`, closing the preview window, or interrupting the terminal session SHALL stop the bot cleanly and print the latency/FPS summary.

#### Scenario: Quit key
- **WHEN** the operator presses `q` while the preview has focus
- **THEN** the loop exits with status zero after the summary is printed

### Requirement: Waiting-for-capture placeholder
While the grabber has produced no frame, the preview SHALL show a placeholder naming the likely causes (capture monitor index, exclusive fullscreen) instead of an empty or frozen window.

#### Scenario: Capture silent
- **WHEN** the loop starts and no frame has arrived
- **THEN** the placeholder appears with capture hints until frames flow

### Requirement: Non-fatal preview
A preview failure (headless environment, missing GUI libraries) SHALL log a warning and disable the preview rather than stop the bot; `--no-preview` SHALL disable it explicitly.

#### Scenario: GUI unavailable
- **WHEN** the window cannot be created or drawn to
- **THEN** the bot keeps running headless and logs why the preview was disabled

#### Scenario: Explicit opt-out
- **WHEN** the bot is started with `--no-preview`
- **THEN** no window is attempted
