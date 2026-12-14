# rotation Specification

## Purpose

Decide when and what to press: at most one keypress per global cooldown, and only against hostile targets.

## Requirements

### Requirement: Global-cooldown gating
The rotation policy SHALL emit at most one action per `control.gcd_ms` window measured from its previous emission, extended by a small humanized pad that never fires early, and SHALL emit nothing while that window is open no matter how many frames arrive.

#### Scenario: Frame burst inside the cooldown
- **WHEN** several frames with a hostile target arrive within one GCD window
- **THEN** exactly one action is emitted and the remaining frames are refused

#### Scenario: Cooldown elapsed
- **WHEN** the window since the last emission has passed
- **THEN** the next rotation key becomes eligible

### Requirement: Key cycling
The policy SHALL cycle through `control.keybinds.rotation` in configured order, advancing to the next key only when an action is actually emitted.

#### Scenario: Successive emissions
- **WHEN** actions are emitted over time
- **THEN** keys come out in the configured order and cycle

#### Scenario: Refused frames do not consume keys
- **WHEN** the gate refuses an action
- **THEN** the key index does not advance

### Requirement: Hostile-only engagement
The brain SHALL produce actions only while at least one target is classified `hostile`; friendly, neutral, and unknown targets leave it idle with no input.

#### Scenario: Friend on screen
- **WHEN** only friendly or neutral targets are visible
- **THEN** no action is produced and the brain state is `idle`

#### Scenario: Hostile on screen, cooldown ready
- **WHEN** a hostile target is visible and the GCD window has passed
- **THEN** an action is produced

### Requirement: Cooldown visibility
The brain SHALL report `cast` while it has just emitted an action, `gcd_wait` while a hostile target is present but the GCD gate holds it back, and `idle` otherwise — the state the preview HUD displays.

#### Scenario: Held back by the gate
- **WHEN** a hostile target is visible inside the GCD window
- **THEN** the reported state is `gcd_wait` and no key is sent
