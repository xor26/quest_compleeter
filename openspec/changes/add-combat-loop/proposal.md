# Proposal

## Why

The brain today is a placeholder: if any hostile plate is visible it cycles keys `1, 2, 3` once per GCD, in dry-run. It doesn't know whether a target is selected, alive or dead, what form the druid is in, or how much health is left. The bridge now reports all of that on every client, including the operator's modern 12.x server (`add-modern-client-vitals`: HP, mana, power, form, target HP). The operator plays a druid and wants a first, simple combat loop that runs live.

## What Changes

First iteration: **bear-only druid loop**, one mob at a time. The operator gave the sequence and the keys:

1. **Find a target**: press `Tab` until the bridge reports a hostile, alive target that no one else has tapped. Clear (`Escape`) any other target.
2. **Bear form**: `9`, unless the bridge already reports bear form.
3. **Faerie Fire**: `X`, once. This pulls the mob.
4. **Fight**: `1` (Maul) once per GCD until the target is dead.
5. **Check health** once out of combat: if HP is below 70 %, go to caster form (`9` again), cast Rejuvenation (`Q`) and Regrowth (`E`, waits out its cast).
6. Repeat from 1.

- `brain/combat.py`: the state machine for this sequence, driven by the bridge state, with an injectable clock and timeouts for the form change, the fight, the post-fight wait and the heal.
- `combat.*` config with the keys and thresholds above; `combat.enabled` switches the brain from the old key cycle to this loop and requires `bridge.enabled`.
- No input at all while the bridge has no reading for the frame (offline, damaged strip) or while the player is dead.
- Live input still goes through the existing `InputController` and safety controls (`--live`, F11 arm, F12 kill, rate limits).

Second iteration, on top of the same sequence (each part is off until its key is set, except movement, which uses WoW's default keys):

- **Emergency in a fight**: below `combat.emergency.below_hp`, press the emergency key (a spell or a potion) once, then not again for `combat.emergency.cooldown_s`.
- **Loot**: after a kill, out of combat, press the interact key once on the corpse and wait `combat.loot.wait_s` (auto-loot must be on).
- **Eat and drink**: out of combat, after the heal, if health is below `combat.rest.eat_below_hp` (food key set) or mana below `combat.rest.drink_below_mana` (drink key set), go to caster form, press food and/or drink, and sit until health and mana are back up, the timeout passes, or a mob attacks.
- **Facing and range**: during a fight, each new "target not in front" error turns the player a step (`A`/`D` held for `combat.movement.turn_step_ms`) toward the nearest hostile plate, or in a default direction when none is on screen; each new "out of range" error walks a step forward (`W`). A Faerie Fire that fails out of range therefore turns into walking up to the mob.

Still deferred: a configurable priority rotation for other classes and specs.

## Capabilities

### New Capabilities

- `combat`: the bear-only druid loop: target, shapeshift, pull, fight (with emergency, facing and range fixes), loot, heal, eat and drink, repeat.

### Modified Capabilities

- `rotation`: the old key cycle and its hostile-plate rule apply only while `combat.enabled` is false.

## Impact

- **Code**: new `brain/combat.py`; `brain/fsm.py` delegates to it; `brain/policy.py` (`Action.move` for long holds), `control/input.py` (holds a movement action for its own duration), `brain/state.py` (frame width); `config.py` and `settings.yaml` (`combat.*`); tests with scripted `PlayerState` sequences.
- **Depends on**: `add-addon-state-bridge` (archived), `add-modern-client-vitals` (form and vitals on the modern client), `add-safety-controls`.
- **Out of scope**: several mobs at once beyond "finish the current one, then take the next", PvP, groups, other classes.
