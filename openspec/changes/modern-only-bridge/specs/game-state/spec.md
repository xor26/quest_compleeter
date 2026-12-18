# Spec Delta

## MODIFIED Requirements

### Requirement: Bridge addon
The project SHALL ship an addon that, at least 20 times per second, paints the player, target, cooldown, range, position, facing, form and last-UI-error state into a fixed strip of solid-colour blocks at the top-left of the screen, starting with a magic block, followed by a checksum block and then the vitals blocks.

#### Scenario: Addon loaded
- **WHEN** the client is running with the addon enabled
- **THEN** the strip is visible at the top-left of the screen and its content changes as the player's health, target or position changes

## REMOVED Requirements

### Requirement: Supported clients
**Reason**: The 1.12.1, 2.4.3 and 3.3.5a clients were dropped; one client is supported.
**Migration**: See "Supported client".

### Requirement: Field availability
**Reason**: There is no client id any more, and no older client without facing; fields are unavailable when the 12.x client makes them secret.
**Migration**: See "Unavailable fields".

### Requirement: Strip decoding
**Reason**: There is no client id to compare with the config; the record version is checked instead.
**Migration**: See "Strip decoding and record version".

## ADDED Requirements

### Requirement: Supported client
The bridge SHALL support exactly one game client: the modern 12.x client running against the operator's own private server. It SHALL NOT target Blizzard's official servers.

#### Scenario: Install
- **WHEN** the operator runs the install tool with the client's AddOns directory and an interface number configured
- **THEN** the addon is installed with that interface number in its `.toc`

#### Scenario: Wrong client
- **WHEN** the installed addon runs in a client whose build is not a 12.x build
- **THEN** the strip shows the error magic and the bot reports the bridge as offline

### Requirement: Unavailable fields
The record SHALL carry an availability mask, and a field that cannot be provided (missing API, secret value, or missing configuration) SHALL be marked unavailable rather than sent as zero.

#### Scenario: Secret field in the record
- **WHEN** a field of the main record would need a secret value
- **THEN** the field is marked unavailable instead of being computed, and the other fields are decoded normally

### Requirement: Strip decoding and record version
The bot SHALL locate the strip in captured frames, verify its magic, record version and checksum, and decode it into a typed player state attached to the game state for that frame.

#### Scenario: Valid strip
- **WHEN** a frame contains a strip of the current record version (4 since `add-navigation`) with a valid checksum
- **THEN** the game state carries every available field: player health, mana and current power, combat flag, form, target state, cooldowns, in-range flag, position, map id and facing

#### Scenario: Corrupt or missing strip
- **WHEN** the magic block is missing or the checksum does not match
- **THEN** the game state's player state is unset for that frame, and no previously decoded values are reused

#### Scenario: Old addon
- **WHEN** the strip carries a record version other than the current one
- **THEN** the reading is reported as a bad header and no player state is decoded

### Requirement: Curve-coloured vitals
The addon SHALL paint the player's health, the player's mana, the player's current power and the target's health as one colour block each after the record, using the client's colour-curve evaluation so that the addon never reads the values, and the bot SHALL decode each block into a percentage from 0 to 100 or report it as unavailable.

#### Scenario: Values in combat
- **WHEN** the player and the target are in combat and their health and power are secret to addons
- **THEN** the decoded player state carries the player's health, mana and current power and the target's health, each within 1 % of the values shown by the game's own unit frames

#### Scenario: No target
- **WHEN** the player has no target
- **THEN** the target health block is painted as unavailable and the decoded target health is unset

#### Scenario: Damaged block
- **WHEN** a vitals block's colour fails the complement or slot-marker check
- **THEN** that value is unset for the frame, and no previously decoded value is reused

### Requirement: Shapeshift form
The record SHALL carry the player's shapeshift form, and the bot SHALL report which form is active together with the power type of the current power value.

#### Scenario: Druid in cat form
- **WHEN** a druid player is in cat form
- **THEN** the decoded player state reports the cat form, power type energy, the energy percentage as current power, and the mana percentage separately

#### Scenario: Druid in bear form
- **WHEN** a druid player is in bear form
- **THEN** the decoded player state reports the bear form, power type rage, and the rage percentage as current power

#### Scenario: Caster form
- **WHEN** a druid player is in no form
- **THEN** the decoded player state reports no form and power type mana, and the mana percentage is set
