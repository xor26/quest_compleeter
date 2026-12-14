# Tasks

- [ ] 1.1 `tools/export_zones.py`: read `WorldMapArea.dbc` → `data/zones.json`; tests on a tiny fixture DBC.
- [ ] 1.2 `nav/coords.py`: zone-relative ↔ yards, distance, bearing; tests.
- [ ] 1.3 `tools/record_route.py` + route JSON schema; tests with a scripted position stream.
- [ ] 1.4 `nav/follower.py`: facing control (turn-hold from bearing error, calibrated turn rate), forward hold, arrival, loop/one-way; tests with a simulated player model.
- [ ] 1.5 `nav/stuck.py`: detection and recovery ladder; tests.
- [ ] 1.6 FSM integration: `travel` state, pause/resume around combat.
- [ ] 1.7 Live: record and follow a 300-yard route in a starting zone 3 times without intervention.
- [ ] 1.8 `pytest -q`, `ruff check .`, `openspec validate add-navigation --strict`.
