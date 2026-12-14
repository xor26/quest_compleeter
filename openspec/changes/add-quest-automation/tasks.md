# Tasks

## 1. Data

- [ ] 1.1 `QuestSource` interface and pfQuest adapter in `tools/import_questdb.py`: parse pfQuest's Lua database tables offline (quests, units, objects, items, zones, locale names) for Classic and TBC; write `data/questdb/<client>/`; copy pfQuest's licence notice next to the data. Tests on a small fixture of pfQuest-format tables.
- [ ] 1.2 `quests/model.py`: quest, objective, spawn types; level/race/class/prerequisite limits; classify unsupported quests.
- [ ] 1.3 Choose the 3.3.5a quest data source (licence and data checked); write the decision into `design.md`; add its adapter.
- [ ] 1.4 Zone name → database zone id table per client and locale, written into the addon by `tools/install_addon.py`; bridge sends the database zone id.

## 2. Client side

- [ ] 2.1 Bridge addon: quest-log record (v2 layout documented in `addon/README.md`), quest id from quest links on 2.4.3/3.3.5a, title + level on 1.12.1; decoder, title/level matching + tests.
- [ ] 2.2 Addon dialogue helper per client: accept / progress / complete / reward rule, driven by the "wanted quest" variable; manual test on each client.
- [ ] 2.3 Prototype the NPC interaction options from the proposal on each client; write the decision into `design.md`.

## 3. Planner

- [ ] 3.1 Plan validation against the database (level, race, class, prerequisites); tests.
- [ ] 3.2 Planner FSM with per-step timeouts; tests with a scripted bridge and fake navigation/combat.
- [ ] 3.3 Objective execution: travel to the spawn cluster (centroid of the nearest spawn points in the zone), search around it, grind until the counter is reached, collect items.
- [ ] 3.4 Live on 1.12.1 and 2.4.3 (and 3.3.5a once 1.3 is done): complete a 5-quest plan in a starting zone without intervention; record the session.
- [ ] 3.5 `pytest -q`, `ruff check .`, `openspec validate add-quest-automation --strict`.
