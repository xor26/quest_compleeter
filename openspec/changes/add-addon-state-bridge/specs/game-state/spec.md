# Spec Delta

## ADDED Requirements

### Requirement: Bridge addon
The project SHALL ship a WoW 3.3.5a addon that, at least 20 times per second, paints the player, target, cooldown, range, position, facing and last-UI-error state into a fixed strip of solid-colour blocks at the top-left of the screen, starting with a magic block and ending with a checksum block.

#### Scenario: Addon loaded
- **WHEN** the game is running with the addon enabled
- **THEN** the strip is visible at the top-left of the screen and its content changes as the player's health, target or position changes

### Requirement: Strip decoding
The bot SHALL locate the strip in captured frames, verify its magic and checksum, and decode it into a typed player state attached to the game state for that frame.

#### Scenario: Valid strip
- **WHEN** a frame contains a strip with a valid checksum
- **THEN** the game state carries the decoded player health, power, combat flag, target state, cooldowns, in-range flag, position, zone and facing

#### Scenario: Corrupt or missing strip
- **WHEN** the magic block is missing or the checksum does not match
- **THEN** the game state's player state is unset for that frame, and no previously decoded values are reused

### Requirement: Bridge liveness
The bot SHALL treat the bridge as offline when the strip fails to decode for the configured number of consecutive frames, or when its frame counter stops changing while new frames are captured, and the preview HUD SHALL show the bridge as offline.

#### Scenario: UI hidden
- **WHEN** the operator hides the game UI
- **THEN** the bridge is reported offline and the player state stays unset
