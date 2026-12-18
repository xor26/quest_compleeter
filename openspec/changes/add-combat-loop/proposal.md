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

- New `brain/combat.py`: the state machine for this sequence, driven by the bridge state, with an injectable clock and timeouts for the form change, the fight, the post-fight wait and the heal.
- `combat.*` config with the keys and thresholds above; `combat.enabled` switches the brain from the old key cycle to this loop and requires `bridge.enabled`.
- No input at all while the bridge has no reading for the frame (offline, damaged strip) or while the player is dead.
- Live input still goes through the existing `InputController` and safety controls (`--live`, F11 arm, F12 kill, rate limits).

Deferred to later iterations (kept in tasks.md): walking to the target and turning to face it, looting, a configurable priority rotation, an in-combat emergency heal, eating and drinking.

## Capabilities

### New Capabilities

- `combat`: the bear-only druid loop: target, shapeshift, pull, fight, heal, repeat.

### Modified Capabilities

- `rotation`: the old key cycle and its hostile-plate rule apply only while `combat.enabled` is false.

## Impact

- **Code**: new `brain/combat.py`; `brain/fsm.py` delegates to it; `config.py` and `settings.yaml` (`combat.*`); tests with scripted `PlayerState` sequences.
- **Depends on**: `add-addon-state-bridge` (archived), `add-modern-client-vitals` (form and vitals on the modern client), `add-safety-controls`.
- **Out of scope**: several mobs at once beyond "finish the current one, then take the next", PvP, groups, other classes.
