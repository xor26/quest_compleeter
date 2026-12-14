# game-state Specification

## Purpose

Give the bot the player's exact state (health, power, casting, target, cooldowns, range, position, zone, facing, UI errors, free bag slots) on the 1.12.1, 2.4.3 and 3.3.5a clients, read only from pixels a small addon paints on screen: no memory reading and no data from the server. Fields a client cannot provide are reported as unavailable, never as zero, and a stale, unreadable or wrong-client strip is reported as offline instead of being guessed.

## Requirements

### Requirement: Supported clients
The bridge SHALL support the 1.12.1, 2.4.3 and 3.3.5a game clients running against the operator's own servers, using one shared addon core and one compatibility layer per client, and SHALL NOT target Blizzard's official servers or their current clients.

#### Scenario: Install for a client
- **WHEN** the operator runs the install tool with a client id and that client's AddOns directory
- **THEN** the addon is installed with that client's interface number and only that client's compatibility layer

#### Scenario: Wrong client
- **WHEN** the installed addon runs in a client whose build does not match the client it was installed for
- **THEN** the strip shows the error magic and the bot reports the bridge as offline

### Requirement: Bridge addon
The project SHALL ship an addon that, at least 20 times per second, paints the player, target, cooldown, range, position, facing and last-UI-error state into a fixed strip of solid-colour blocks at the top-left of the screen, starting with a magic block and ending with a checksum block, using the same record layout on every supported client.

#### Scenario: Addon loaded
- **WHEN** a supported client is running with the addon enabled
- **THEN** the strip is visible at the top-left of the screen and its content changes as the player's health, target or position changes

### Requirement: Field availability
The record SHALL carry the client id and an availability mask, and a field that the running client cannot provide SHALL be marked unavailable rather than sent as zero.

#### Scenario: Facing on an older client
- **WHEN** the client does not expose the player's facing
- **THEN** the decoded player state reports facing as unset while the other fields are decoded normally

### Requirement: Strip decoding
The bot SHALL locate the strip in captured frames, verify its magic and checksum, and decode it into a typed player state, including the client id, attached to the game state for that frame.

#### Scenario: Valid strip
- **WHEN** a frame contains a strip with a valid checksum
- **THEN** the game state carries the client id and every available field: player health, power, combat flag, target state, cooldowns, in-range flag, position, zone and facing

#### Scenario: Corrupt or missing strip
- **WHEN** the magic block is missing or the checksum does not match
- **THEN** the game state's player state is unset for that frame, and no previously decoded values are reused

#### Scenario: Client differs from config
- **WHEN** the decoded client id differs from the configured client
- **THEN** the bot logs an error and treats the bridge as offline

### Requirement: Bridge liveness
The bot SHALL treat the bridge as offline when the strip fails to decode for the configured number of consecutive frames, or when its frame counter stops changing while new frames are captured, and the preview HUD SHALL show the bridge as offline.

#### Scenario: UI hidden
- **WHEN** the operator hides the game UI
- **THEN** the bridge is reported offline and the player state stays unset
