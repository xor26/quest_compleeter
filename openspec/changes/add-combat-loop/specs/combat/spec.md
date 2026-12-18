# Spec Delta

## ADDED Requirements

### Requirement: Bear-only combat loop
With `combat.enabled` true, the brain SHALL repeat this sequence: select a valid target with the target key, enter bear form, press Faerie Fire once, press Maul once per GCD until the target is dead or gone, and then check health out of combat. It SHALL send at most one key per `control.gcd_ms`.

#### Scenario: One full fight
- **WHEN** the bridge reports a valid target, the player in caster form, then in bear form, then the target dead, then out of combat at 90 % HP
- **THEN** the keys sent are the bear-form key, Faerie Fire, Maul once per GCD while the target lives, and then the target key again

#### Scenario: Already in bear form
- **WHEN** a valid target is selected and the bridge reports bear form
- **THEN** the bear-form key is not pressed and Faerie Fire is next

### Requirement: Valid targets only
The brain SHALL fight only targets the bridge reports as hostile, alive and not tapped by another player, SHALL clear any other selected target with the clear-target key, and SHALL press the target key only while a hostile nameplate is visible when `combat.tab_needs_plate` is true.

#### Scenario: Friendly selected by Tab
- **WHEN** the selected target is friendly
- **THEN** the clear-target key is sent and no attack key is sent

#### Scenario: Nothing around
- **WHEN** no target is selected and no hostile plate is visible
- **THEN** no key is sent

### Requirement: Form changes follow the bridge
The brain SHALL press the bear-form key only while the bridge reports a form other than the one wanted, and SHALL press it again only after `combat.form_timeout_s` without the form changing. When the client reports no form, the brain SHALL assume one press changes the form.

#### Scenario: Form change lags
- **WHEN** the bear-form key was pressed and the bridge still reports caster form one frame later
- **THEN** the key is not pressed again before `combat.form_timeout_s`

### Requirement: Heal between fights
After a fight, the brain SHALL wait until the player is out of combat; if health is then below `combat.heal_below_hp`, it SHALL return to caster form, press Rejuvenation, then Regrowth, and wait out Regrowth's cast before looking for the next target. If the player stays in combat for `combat.after_fight_s`, or enters combat during the heal, the brain SHALL go back to finding a target.

#### Scenario: Low health after a fight
- **WHEN** the target dies and the player is out of combat at 55 % HP in bear form
- **THEN** the keys sent are the bear-form key, Rejuvenation and Regrowth, and the target key only after the Regrowth cast ends

#### Scenario: Healthy after a fight
- **WHEN** the target dies and the player is out of combat at 85 % HP
- **THEN** no form or heal key is sent and the next key is the target key

#### Scenario: Another mob attacks
- **WHEN** the target dies but the player stays in combat for `combat.after_fight_s`
- **THEN** the brain goes back to finding a target without leaving bear form

### Requirement: Timeouts
The fight SHALL end after `combat.fight_timeout_s` with the target cleared, and the heal SHALL end after `combat.heal_timeout_s`; both log the timeout.

#### Scenario: Mob never dies
- **WHEN** the target stays alive for `combat.fight_timeout_s`
- **THEN** the clear-target key is sent and the brain moves on to the health check

### Requirement: No input without a reading
The brain SHALL send no key on a frame without a bridge reading, and none while the player is dead or a ghost.

#### Scenario: Bridge offline mid-fight
- **WHEN** the bridge has no reading during a fight
- **THEN** no key is sent until a reading comes back, and the fight then continues

#### Scenario: Player died
- **WHEN** the bridge reports the player dead
- **THEN** no key is sent until the player is alive again, and the brain then starts by finding a target
