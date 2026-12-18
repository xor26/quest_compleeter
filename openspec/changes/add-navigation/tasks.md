# Tasks

## 1. Bridge map id (record v4)

- [x] 1.1 `addon/README.md`: record version 4, zone field → map id (`C_Map.GetBestMapForUnit`), no zone table; then `Bridge.lua`/`Readers.lua`/`Encoder.lua` and `perception/bridge.py` (`map_id`) together; `tools/install_addon.py` without `--zones`; `docs/bridge.md`; tests. *Done as planned. `Read.Position` returns the map id with x and y; mask bit 8 is set only with the position. Old sessions without `map_id` still replay.*
- [x] 1.2 `add-quest-automation`: zone key becomes the bridge's `uiMapID`, mapped to database zones offline. *Proposal and task 1.4 of that change rewritten; its spec did not name the zone table.*

## 2. Navigation

- [x] 2.1 `nav/coords.py`: map units ↔ yards, distance, bearing, angle error; `MapScaleStore` (`data/map_scale.json`); tests. *Cache file is `data/map_scale.json` (keyed by map, not zone).*
- [x] 2.2 `nav/calibrate.py`: calibration move (both axes with facing, aspect otherwise), blocked retry; `tools/map_scale.py`; tests with a simulated player model. *`tools/map_scale.py` (list/set/forget) instead of `tools/calibrate_zone.py`: calibration needs live input, so it runs in the loop. Two good moves, smallest width wins (a partly blocked move only inflates it); turns always the same way between moves, because the simulator showed that alternating turns walks back into the same wall.*
- [x] 2.3 `nav/facing.py`: bridge facing when available, otherwise estimate from recent positions while moving, dead reckoning across turns; tests for both paths.
- [x] 2.4 `nav/goto.py` and the input change (movement hold extends or ends a held key); tests with the simulated player model. *Intermediate waypoints keep forward held; only the final point releases it.*
- [x] 2.5 `nav/route.py` (schema, recorder, follower) and `tools/record_route.py`; tests with a scripted position stream and the simulated player. *`tools/record_route.py` reads only the strip and never sends input.*
- [x] 2.6 `nav/stuck.py`: detection and recovery ladder; tests. *Back-off is three parts (release forward, back, turn 45°), queued over frames.*
- [x] 2.7 `nav/navigator.py` and the brain: travel, pause/resume around combat, Tab only on grind routes; config `nav.*`; HUD; recorder and replay carry the scale table and route; README. *Replay uses a memory-only scale store, so it never writes the live cache. Combat `seek_targets` is false while travelling and true on grind routes and after arrival.*
- [x] 2.8 `pytest -q`, `ruff check .`, `openspec validate add-navigation --strict`. *285 passed, 5 skipped (35 navigation tests in `tests/test_nav.py` on a simulated player, `tests/navsim.py`); ruff clean; this change, `modern-only-bridge` and `add-quest-automation` validate.*

## 3. Live (operator)

- [ ] 3.1 Reinstall the addon; `/qcb` shows a map id; walking into a city changes it.
- [ ] 3.2 Calibrate a starting zone (dry-run first, then live); check `tools/map_scale.py list` against a known distance.
- [ ] 3.3 Go to 3 points 100–200 yards away (`nav.goto`), then record a 300-yard route and follow it 3 times without intervention.
- [ ] 3.4 Grind along a looped route with `combat.enabled: true` for 10 kills.
