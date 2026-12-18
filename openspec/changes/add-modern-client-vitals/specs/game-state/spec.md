# Spec Delta

## MODIFIED Requirements

### Requirement: Supported clients
The bridge SHALL support the 1.12.1, 2.4.3 and 3.3.5a game clients and a modern 12.x client, each running against the operator's own servers, using one shared addon core and one compatibility layer per client, and SHALL NOT target Blizzard's official servers.

#### Scenario: Install for a client
- **WHEN** the operator runs the install tool with a client id and that client's AddOns directory
- **THEN** the addon is installed with that client's interface number and only that client's compatibility layer

#### Scenario: Install for the modern client
- **WHEN** the operator installs for the `modern` client with an interface number configured
- **THEN** the addon's `.toc` carries that interface number and the modern compatibility layer is the only one installed

#### Scenario: Wrong client
- **WHEN** the installed addon runs in a client whose build does not match the client it was installed for
- **THEN** the strip shows the error magic and the bot reports the bridge as offline

## ADDED Requirements

### Requirement: Curve-coloured vitals
On a client where health and power are secret values, the addon SHALL paint the player's health, the player's mana, the player's current power and the target's health as one colour block each after the record, using the client's colour-curve evaluation so that the addon never reads the values, and the bot SHALL decode each block into a percentage from 0 to 100 or report it as unavailable.

#### Scenario: Values in combat
- **WHEN** the player and the target are in combat on the modern client and their health and power are secret to addons
- **THEN** the decoded player state carries the player's health, mana and current power and the target's health, each within 1 % of the values shown by the game's own unit frames

#### Scenario: No target
- **WHEN** the player has no target
- **THEN** the target health block is painted as unavailable and the decoded target health is unset

#### Scenario: Damaged block
- **WHEN** a vitals block's colour fails the complement or slot-marker check
- **THEN** that value is unset for the frame, and no previously decoded value is reused

#### Scenario: Secret field in the record
- **WHEN** a field of the main record would need a secret value on the modern client
- **THEN** the field is marked unavailable instead of being computed

### Requirement: Shapeshift form
The record SHALL carry the player's shapeshift form on clients that use record version 2, and the bot SHALL report which form is active together with the power type of the current power value.

#### Scenario: Druid in cat form
- **WHEN** a druid player is in cat form on the modern client
- **THEN** the decoded player state reports the cat form, power type energy, the energy percentage as current power, and the mana percentage separately

#### Scenario: Druid in bear form
- **WHEN** a druid player is in bear form on the modern client
- **THEN** the decoded player state reports the bear form, power type rage, and the rage percentage as current power

#### Scenario: Caster form
- **WHEN** a druid player is in no form
- **THEN** the decoded player state reports no form and power type mana, and the mana percentage is set
