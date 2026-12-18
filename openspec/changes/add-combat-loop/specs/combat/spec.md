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

### Requirement: Emergency in a fight
When `combat.emergency.key` is set and player health falls below `combat.emergency.below_hp` while pulling or fighting, the brain SHALL press the emergency key at the next GCD slot, before Maul, and SHALL NOT press it again for `combat.emergency.cooldown_s`.

#### Scenario: Health drops mid-fight
- **WHEN** health falls to 30 % during a fight with the emergency threshold at 35 %
- **THEN** the next key is the emergency key, then Maul, and the emergency key is not pressed again within its cooldown

#### Scenario: No emergency key
- **WHEN** `combat.emergency.key` is not set
- **THEN** the fight goes on with Maul only

### Requirement: Loot after a kill
When `combat.loot.key` is set, after a fight ends with the target dead and the player out of combat, the brain SHALL press the loot key once while the corpse is still selected and wait `combat.loot.wait_s` before the health check.

#### Scenario: Kill then loot
- **WHEN** the target dies and combat drops
- **THEN** the loot key is sent once, and no other key is sent for `combat.loot.wait_s`

#### Scenario: Still in combat
- **WHEN** the target dies but the player stays in combat
- **THEN** no loot key is sent and the brain looks for the next target

### Requirement: Eat and drink
Out of combat after the heal step, the brain SHALL rest when health is below `combat.rest.eat_below_hp` and a food key is set, or mana is known and below `combat.rest.drink_below_mana` and a drink key is set: return to caster form, press the needed keys, and wait until health reaches `combat.rest.until_hp` and mana reaches `combat.rest.until_mana`, until `combat.rest.timeout_s`, or until the player enters combat.

#### Scenario: Low mana after a fight
- **WHEN** a fight ends with the player out of combat at 90 % HP and 20 % mana, the drink key set and the threshold at 40 %
- **THEN** the keys are the bear-form key, then the drink key, and the brain waits until mana reaches the resume level before pressing the target key

#### Scenario: Attacked while resting
- **WHEN** the player enters combat while resting
- **THEN** the brain stops resting and looks for a target

### Requirement: Facing and range by error feedback
During a fight, for each new UI error after the fight started, the brain SHALL turn a step on "target not in front" (toward the hostile plate nearest the screen centre, or `combat.movement.default_turn` when no hostile plate is visible) and walk a step forward on "out of range", and SHALL send no other key until the step is over.

#### Scenario: Mob behind the player
- **WHEN** a "target not in front" error arrives during a fight and no hostile plate is on screen
- **THEN** the default turn key is held for `combat.movement.turn_step_ms`, and Maul follows after it

#### Scenario: Mob left of centre
- **WHEN** a "target not in front" error arrives and the only hostile plate is left of the screen centre
- **THEN** the turn-left key is held

#### Scenario: Out of range
- **WHEN** an "out of range" error arrives during a fight
- **THEN** the forward key is held for `combat.movement.forward_step_ms`

#### Scenario: Old error
- **WHEN** the last UI error is from before the fight started
- **THEN** no movement key is sent
