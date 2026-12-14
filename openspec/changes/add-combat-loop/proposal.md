# Proposal

## Why

The brain today is a placeholder: if any hostile plate is visible it cycles keys `1, 2, 3` once per GCD, in dry-run. It doesn't know whether a target is selected, alive, in range or in front of the player, whether a spell is off cooldown, or whether the player is about to die. With the bridge (`add-addon-state-bridge`) and the safety controls (`add-safety-controls`) in place, the bot can run a real, live single-target combat loop on the operator's server.

## What Changes

- **Full FSM** in `brain/fsm.py`: `IDLE → ACQUIRE → APPROACH → ENGAGE → LOOT → REST`, each state with a timeout and a fallback, driven by the bridge state; CV plates are used to choose and face targets.
- **Targeting**: the target key (`Tab`) selects the nearest enemy; the bridge confirms that the target is hostile, alive and not tapped by someone else. Friendly or neutral targets are cleared.
- **Facing and range**: when the bridge reports "target not in front" or out of range, turn toward the target's plate (horizontal screen offset → turn-key hold time) and move forward until in range.
- **Priority rotation**: `control.rotation` becomes a priority list of `{key, spell, when}` entries (`when`: target HP below/above, player power above, not on cooldown, …). The first usable entry fires when the GCD is ready. The plain key list stays supported.
- **Rest and survival**: below `combat.rest_hp`/`rest_mana` out of combat, press the eat/drink key and wait; below `combat.emergency_hp` in combat, use the configured emergency key.
- **Loot**: after a kill, interact with the corpse (autoloot on) within a timeout.
- **Live input** goes through the existing `InputController` and is allowed only when `--live` is given, the safety controls are armed and the bridge is online.

## Capabilities

### New Capabilities

- `combat`: finding, engaging, killing and looting a single target, plus resting.

### Modified Capabilities

- `rotation`: priority entries with conditions alongside the plain key cycle.

## Impact

- **Code**: `brain/fsm.py`, `brain/policy.py`, `brain/state.py`, `config.py`/`settings.yaml` (`combat.*`, richer `control.rotation`), `control/input.py` (turn/move holds), tests with scripted bridge states.
- **Depends on**: `add-safety-controls`, `add-addon-state-bridge`. Recommended: `add-session-recorder` (to replay fights), `optimize-detection-throughput`.
- **Out of scope**: multiple adds handling beyond "finish current target, then next", PvP, group play, class-specific rotations beyond config.
