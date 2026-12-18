# Tasks

## 1. Bear-only loop (iteration 1)

- [x] 1.1 Config: `combat.*` (enabled, keys, heal threshold, timeouts, `tab_needs_plate`), `combat.enabled` requires `bridge.enabled`; tests. *Defaults are the operator's keys (9, x, 1, q, e, escape). Also `after_fight_s` (4 s) for the wait for combat to drop. `settings.yaml` ships with `enabled: false`, because the bridge is off there too.*
- [x] 1.2 `brain/combat.py`: states, GCD gate, injectable clock, timeouts; `Brain` delegates when enabled; HUD shows the combat state. *HUD key column also shows the action's reason. The decoder now also reads form id 8 (Dire Bear on clients that keep the old id) as bear, so the loop never toggles out of Dire Bear. No acquire timeout: with nothing to target the loop just waits.*
- [x] 1.3 Table-driven tests with scripted `PlayerState` sequences for every spec scenario, on a client with form and on one without. *`tests/test_combat.py`, 26 tests.*
- [x] 1.4 `pytest -q`, `ruff check .`, `openspec validate add-combat-loop --strict`. *233 passed, 5 skipped; ruff clean; valid.*
- [ ] 1.5 Live (operator): dry-run first and compare the HUD state with the game; then 10 bear kills of a low-level mob type without intervention.

## 2. Later iterations

- [ ] 2.1 Facing and range: turn toward the target's plate on "target not in front", walk in on "out of range"; turn-hold calibration helper.
- [ ] 2.2 Loot after a kill.
- [ ] 2.3 Priority rotation in `RotationPolicy` (`{key, spell, when}` entries).
- [ ] 2.4 In-combat emergency heal; eat/drink rest.
- [ ] 2.5 Replay a recorded fight (`add-session-recorder`) and check the decision trace.
