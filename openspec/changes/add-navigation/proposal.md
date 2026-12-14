# Proposal

## Why

To complete quests, the bot has to get from one place to another: to a quest giver, to the area where the quest mobs are, and back. The combat loop only moves a few steps toward a selected target. Once the bridge reports position, zone and facing, the bot can follow routes.

## What Changes

- **Coordinates**: convert the bridge's zone-relative map position (0–1) to yards using zone bounds from the client's `WorldMapArea.dbc`, exported once to `data/zones.json` by `tools/export_zones.py` (the operator owns the server and its DBC files).
- **Routes**: a route is a named list of waypoints (`zone`, `x`, `y`) stored in `data/routes/*.json`. **Record mode** (`tools/record_route.py`) saves a waypoint every N yards while the operator walks the path in game.
- **Path following**: turn toward the next waypoint (facing from the bridge → turn-key hold), hold forward, advance when inside the arrival radius. Supports looped (grind) and one-way (travel) routes.
- **Stuck recovery**: if the position does not change by more than M yards in T seconds while moving forward, try jump, then strafe left/right, then step back to the previous waypoint; give up after K attempts and stop with a log line.
- **Combat interruption**: when the combat FSM leaves `idle`, navigation pauses and resumes from the nearest waypoint afterwards.

## Capabilities

### New Capabilities

- `navigation`: moving the player along recorded routes.

## Impact

- **New**: `src/wowbot/nav/` (coords, routes, follower, stuck detector), `tools/export_zones.py`, `tools/record_route.py`, `data/zones.json`.
- **Code**: `brain/fsm.py` (travel state), `control/input.py` (movement holds), config `nav.*`.
- **Depends on**: `add-addon-state-bridge`, `add-safety-controls`; integrates with `add-combat-loop`.
- **Out of scope**: automatic pathfinding over navmeshes (possible later with the server's mmaps), flying, swimming routes, transports.
