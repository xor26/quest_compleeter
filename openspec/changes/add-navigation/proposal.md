# Proposal

## Why

To complete quests, the bot has to get from one place to another: to a quest giver, to the area where the quest mobs are, and back. The combat loop only moves a few steps toward a selected target. Once the bridge reports position and zone, the bot can travel to points and follow routes.

Navigation must work the same on all three supported clients (1.12.1, 2.4.3, 3.3.5a) and must not need anything from the server or from the client's game files. It uses only what the bridge reports and what the bot measures itself.

## What Changes

- **Coordinates without game files**: positions stay in the bridge's zone-relative map units (0–1). The yards-per-map-unit scale of each zone is **measured by the bot**: hold forward for a known time at run speed (~7 yd/s), compare the distance moved on the map, and cache the result per zone in `data/zone_scale.json`. Zone keys are the quest database's zone ids (see `add-quest-automation`), so the same key means the same zone on every client.
- **Go-to-point travel**: turn toward a target point (facing from the bridge where available, otherwise estimated from the last few positions while moving), hold forward, stop inside the arrival radius. Quest planning uses this to reach the spawn areas and NPC positions from the quest database.
- **Routes**: a route is a named list of waypoints (`zone`, `x`, `y`) in `data/routes/*.json`. **Record mode** (`tools/record_route.py`) saves a waypoint every N yards while the operator walks the path. Routes are for paths where straight-line travel gets stuck (around mountains, through towns, into caves). Looped (grind) and one-way (travel) routes are supported.
- **Stuck recovery**: if the position does not change by more than M yards in T seconds while moving forward, try jump, then strafe left/right, then step back; give up after K attempts and stop with a log line.
- **Combat interruption**: when the combat FSM leaves `idle`, navigation pauses and resumes toward the same point or the nearest remaining waypoint afterwards.

## Capabilities

### New Capabilities

- `navigation`: moving the player to points and along recorded routes.

## Impact

- **New**: `src/wowbot/nav/` (coords and zone scale, facing estimator, go-to, route follower, stuck detector), `tools/record_route.py`, `tools/calibrate_zone.py`.
- **Code**: `brain/fsm.py` (travel state), `control/input.py` (movement holds), config `nav.*`.
- **Depends on**: `add-addon-state-bridge`, `add-safety-controls`; integrates with `add-combat-loop`; zone ids from `add-quest-automation`'s database import.
- **Out of scope**: automatic pathfinding over navmeshes, flying, swimming routes, transports, cross-continent travel. Reading server data or client game files (DBC).
