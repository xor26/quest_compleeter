# Tasks

## 1. Bear-only loop (iteration 1)

- [x] 1.1 Config: `combat.*` (enabled, keys, heal threshold, timeouts, `tab_needs_plate`), `combat.enabled` requires `bridge.enabled`; tests. *Defaults are the operator's keys (9, x, 1, q, e, escape). Also `after_fight_s` (4 s) for the wait for combat to drop. `settings.yaml` ships with `enabled: false`, because the bridge is off there too.*
- [x] 1.2 `brain/combat.py`: states, GCD gate, injectable clock, timeouts; `Brain` delegates when enabled; HUD shows the combat state. *HUD key column also shows the action's reason. The decoder now also reads form id 8 (Dire Bear on clients that keep the old id) as bear, so the loop never toggles out of Dire Bear. No acquire timeout: with nothing to target the loop just waits.*
- [x] 1.3 Table-driven tests with scripted `PlayerState` sequences for every spec scenario, on a client with form and on one without. *`tests/test_combat.py`, 26 tests.*
- [x] 1.4 `pytest -q`, `ruff check .`, `openspec validate add-combat-loop --strict`. *233 passed, 5 skipped; ruff clean; valid.*
- [ ] 1.5 Live (operator): dry-run first and compare the HUD state with the game; then 10 bear kills of a low-level mob type without intervention.

## 2. Iteration 2

- [x] 2.1 Facing and range by UI-error feedback (turn step toward the nearest hostile plate or a default side, forward step); `Action.move` holds in `InputController`; frame width in `GameState`. *Movement keys default to WoW's `a`/`d`/`w` and are on; each can be set to null. The hold is `hold_ms` within 5 %. The recorder also stores the frame width and the move flag so replays turn the same way.*
- [x] 2.2 Loot after a kill (interact key, wait). *Not after a fight timeout (the target isn't ours).*
- [x] 2.3 Emergency key in a fight with its own cooldown. *Also checked while pulling.*
- [x] 2.4 Eat and drink after the heal, with resume levels and timeout. *The heal decision is made after the fight; the rest decision again after the heal, on the current health and mana. No drink when mana is unknown.*
- [x] 2.5 Tests for every new scenario; `pytest -q`, `ruff check .`, `openspec validate add-combat-loop --strict`. *17 new tests in `tests/test_combat.py` (43 there); 263 passed, 5 skipped; ruff clean; valid.*
- [ ] 2.6 Live (operator): set the emergency, loot, food and drink keys; tune `turn_step_ms` so one step is about 45°; 10 kills including at least one mob that ends up behind the player.

## 3. Later

- [ ] 3.1 Priority rotation in `RotationPolicy` (`{key, spell, when}` entries) for other classes and specs.
- [ ] 3.2 Replay a recorded fight (`add-session-recorder`) and check the decision trace.
