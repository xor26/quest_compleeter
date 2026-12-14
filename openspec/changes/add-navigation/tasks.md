# Tasks

- [ ] 1.1 `nav/coords.py`: zone-relative ↔ yards with a per-zone scale, distance, bearing; `data/zone_scale.json` cache; tests.
- [ ] 1.2 `tools/calibrate_zone.py` and the in-loop calibration move (run speed × time vs map distance, retry in another direction); tests with a simulated player model.
- [ ] 1.3 `nav/facing.py`: bridge facing when available, otherwise estimate from recent positions while moving; tests for both paths.
- [ ] 1.4 `nav/goto.py`: go-to-point (turn-hold from bearing error with a calibrated turn rate, forward hold, arrival); tests with the simulated player model.
- [ ] 1.5 `tools/record_route.py` + route JSON schema; `nav/follower.py` (loop/one-way); tests with a scripted position stream.
- [ ] 1.6 `nav/stuck.py`: detection and recovery ladder; tests.
- [ ] 1.7 FSM integration: `travel` state, pause/resume around combat.
- [ ] 1.8 Live, once per client (1.12.1, 2.4.3, 3.3.5a): calibrate a starting zone, go to 3 points 100–200 yards away, and follow a recorded 300-yard route 3 times without intervention.
- [ ] 1.9 `pytest -q`, `ruff check .`, `openspec validate add-navigation --strict`.
