# Tasks

## 1. Model

- [ ] 1.1 Config: `combat.*` thresholds and timeouts, priority-entry schema for `control.rotation` (plain key list still valid); tests.
- [ ] 1.2 FSM states, transitions and timeouts with an injectable clock; table-driven tests with scripted `PlayerState` sequences.

## 2. Behaviour

- [ ] 2.1 Targeting and validity checks (hostile, alive, not tapped).
- [ ] 2.2 Facing/range correction using plate screen position + bridge UI error; turn-hold calibration helper.
- [ ] 2.3 Priority rotation in `RotationPolicy`.
- [ ] 2.4 Rest, emergency, loot.

## 3. Verify

- [ ] 3.1 Replay a recorded fight (`add-session-recorder`) and check the decision trace.
- [ ] 3.2 Live on the operator's server: 10 kills of a low-level mob type without intervention; record the session.
- [ ] 3.3 `pytest -q`, `ruff check .`, `openspec validate add-combat-loop --strict`.
