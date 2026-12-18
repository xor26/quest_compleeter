# Tasks

## 1. Data

- [ ] 1.1 `QuestSource` interface and the chosen source's adapter in `tools/import_questdb.py` (quests, units, objects, items, zones, locale names), offline; write `data/questdb/`; copy the source's licence notice next to the data. Tests on a small fixture in the source's format.
- [ ] 1.2 `quests/model.py`: quest, objective, spawn types; level/race/class/prerequisite limits; classify unsupported quests.
- [ ] 1.3 Choose the quest data source for the operator's 12.x server (licence and data checked); write the decision into `design.md`. Do this before 1.1.
- [ ] 1.4 Zone name → database zone id table per locale (`data/questdb/zones_<locale>.json`), written into the addon by `tools/install_addon.py`; bridge sends the database zone id.

## 2. Client side

- [ ] 2.1 Bridge addon: quest-log record (layout documented in `addon/README.md`), quest ids from `C_QuestLog`, secret values reported unavailable; decoder + tests.
- [ ] 2.2 Addon dialogue helper: accept / progress / complete / reward rule, driven by the "wanted quest" variable; manual test in the client.
- [ ] 2.3 Prototype the NPC interaction options from the proposal; write the decision into `design.md`.

## 3. Planner

- [ ] 3.1 Plan validation against the database (level, race, class, prerequisites); tests.
- [ ] 3.2 Planner FSM with per-step timeouts; tests with a scripted bridge and fake navigation/combat.
- [ ] 3.3 Objective execution: travel to the spawn cluster (centroid of the nearest spawn points in the zone), search around it, grind until the counter is reached, collect items.
- [ ] 3.4 Live: complete a 5-quest plan in a starting zone without intervention; record the session.
- [ ] 3.5 `pytest -q`, `ruff check .`, `openspec validate add-quest-automation --strict`.
