# Tasks

## 1. Data

- [ ] 1.1 Confirm the server core and set up a read-only DB user; `tools/export_quests.py` with a schema adapter; tests on a SQLite fixture with a few quests.
- [ ] 1.2 `quests/model.py`: quest, objective, spawn types; classify unsupported quests.

## 2. Client side

- [ ] 2.1 Bridge addon: quest-log record (v2 layout documented in `addon/README.md`); decoder + tests.
- [ ] 2.2 Addon dialogue helper: accept / progress / complete / reward rule, driven by the "wanted quest" variable; manual test on the server.
- [ ] 2.3 Prototype the NPC interaction options from the proposal; write the decision into `design.md`.

## 3. Planner

- [ ] 3.1 Planner FSM with per-step timeouts; tests with a scripted bridge and fake navigation/combat.
- [ ] 3.2 Objective execution: travel to the spawn cluster (centroid of spawn points), grind until the counter is reached, collect items.
- [ ] 3.3 Live: complete a 5-quest plan in a starting zone without intervention; record the session.
- [ ] 3.4 `pytest -q`, `ruff check .`, `openspec validate add-quest-automation --strict`.
