# Spec Delta

## ADDED Requirements

### Requirement: Combat state machine
The brain SHALL move through `idle`, `acquire`, `approach`, `engage`, `loot` and `rest` based on the bridge state, and every state except `idle` SHALL have a timeout after which the brain clears its target and returns to `idle`.

#### Scenario: Acquire times out
- **WHEN** no valid target is selected within the acquire timeout
- **THEN** the brain returns to `idle` and logs the timeout

#### Scenario: Target dies
- **WHEN** the bridge reports the current target dead
- **THEN** the brain moves to `loot`

### Requirement: Valid targets only
The brain SHALL engage only targets the bridge reports as hostile, alive and not tapped by another player, and SHALL clear any other selected target.

#### Scenario: Friendly selected by Tab
- **WHEN** the target key selects a friendly unit
- **THEN** no attack key is sent and the target is cleared

### Requirement: Facing and range correction
When the bridge reports the target out of range or not in front, the brain SHALL turn toward the target's nameplate and move toward it until the condition clears or the approach timeout expires.

#### Scenario: Target behind the player
- **WHEN** the last UI error is "target not in front"
- **THEN** the brain holds the turn key toward the plate's screen side until the error clears

### Requirement: Rest and emergency
Out of combat, the brain SHALL rest while player health or power is below the configured rest thresholds; in combat, it SHALL use the emergency key once when health falls below the emergency threshold, if that key is off cooldown.

#### Scenario: Low mana after a fight
- **WHEN** combat ends with mana below `combat.rest_mana`
- **THEN** the brain presses the drink key and stays in `rest` until mana reaches the resume threshold or the rest timeout expires

### Requirement: Live only when armed
Combat input SHALL be sent only when `--live` is given, the safety controls are armed and the bridge is online; otherwise the brain still runs and shows its decisions in the HUD.

#### Scenario: Bridge offline
- **WHEN** the bridge goes offline during combat in live mode
- **THEN** no further key is sent until it comes back
