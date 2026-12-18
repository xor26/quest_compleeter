# Proposal

## Why

To complete quests, and to grind beyond the mobs that walk into Tab range, the bot has to get from one place to another: to a quest giver, to the area where the quest mobs are, and along a grinding path. The combat loop only steps forward or turns on a UI error. The bridge already reports the map position and, where the client allows it, the facing, so the bot can travel to points and follow routes.

Navigation must not need anything from the server or from the client's game files. It uses only what the bridge paints and what the bot measures itself.

## What Changes

- **Map id instead of zone id (bridge record v4)**: `C_Map.GetPlayerMapPosition` returns coordinates relative to the map `C_Map.GetBestMapForUnit("player")` picks (a zone, a city, a cave), so positions are only comparable, and a scale only valid, within one such map. The bridge's zone field becomes that `uiMapID`. It needs no zone name table, so the install tool stops writing one and the record works in every client language. The record version goes to 4, so an old addon is reported as needing a reinstall instead of sending zone 0.
- **Coordinates without game files**: positions stay in the bridge's map units (0–1). The yards per map unit of each map are **measured by the bot**: hold forward for a known time at run speed (7 yd/s), compare the distance moved on the map, and cache the result per map id in `data/map_scale.json`. Maps are assumed 3:2 (the world map canvas) unless the bridge reports facing, which lets one move measure both axes.
- **Go-to-point travel**: turn toward a target point (facing from the bridge where available, otherwise estimated from the last positions while moving), hold forward, stop inside the arrival radius.
- **Routes**: a route is a named list of waypoints (`map`, `x`, `y`) in `data/routes/<name>.json`. **Record mode** (`tools/record_route.py`) saves a waypoint every N yards while the operator walks the path. Looped routes are grind paths (the combat loop looks for targets along them); one-way routes and single points are travel (the bot only fights back).
- **Stuck recovery**: if the position moves less than M yards in T seconds while forward is held, try jump, strafe left, strafe right (when their keys are set), then step back and turn; stop navigation with a log line after K failed tries.
- **Combat interruption**: navigation only drives while the combat loop is looking for a target and the player is out of combat. It releases forward when combat takes over, and afterwards resumes toward the same point or the nearest of the next few waypoints.

## Capabilities

### New Capabilities

- `navigation`: moving the player to points and along recorded routes.

### Modified Capabilities

- `game-state`: the bridge reports the map id of the position instead of a zone id from a name table (record v4).

## Impact

- **New**: `src/wowbot/nav/` (coords and map scale store, calibration, facing tracker, go-to, route recorder and follower, stuck detector, navigator), `tools/record_route.py`, `tools/map_scale.py`.
- **Code**: `brain/fsm.py` (travel), `brain/combat.py` (look for targets only on grind routes), `control/input.py` (a movement hold on a held key extends or ends it), config `nav.*` and more `combat.movement` keys, the bridge encoder and decoder (`map_id`, v4), `tools/install_addon.py` (no zone table), the recorder (map scales and route in `session.json`).
- **Changes another plan**: `add-quest-automation` maps the bridge's `uiMapID` to its database zones offline instead of shipping a zone name table to the addon.
- **Out of scope**: pathfinding over navmeshes, flying, swimming, transports, travel across maps (a route may cross a map boundary, a single point may not), corpse runs. Reading server data or client game files (DBC).
