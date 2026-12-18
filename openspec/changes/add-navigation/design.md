# Design

## Context

The bridge paints the player's map position (`C_Map.GetPlayerMapPosition` on the map `C_Map.GetBestMapForUnit("player")` picks), and the facing (`GetPlayerFacing`) when the client does not make it secret. Input is one action per frame (`brain.tick` → `InputController.perform`); movement keys are non-blocking holds. Nothing gives the size of a map in yards without reading game files, so the bot measures it.

## Decisions

1. **Key by `uiMapID`, record v4.** Coordinates are relative to the map `GetBestMapForUnit` returns, which changes when the player walks into a city or a cave. A scale or a waypoint is only meaningful together with that map id, so the bridge sends it in the former zone field (3 sextets, up to 262143). The addon no longer needs the zone name table (`Config.lua` `zones`, `tools/install_addon.py --zones`), so it goes away; `add-quest-automation` will map `uiMapID` to its database zones in Python. The layout is unchanged, but the meaning of a field changed, so the record version goes to 4: an old addon shows as "reinstall" instead of navigation silently getting no map id.

2. **Map units and yards.** Map x grows east, y grows south. With a map `width_yd` × `height_yd`, a step `(dx, dy)` in map units is `east = dx·W`, `north = −dy·H` yards. WoW facing is 0 north and grows counterclockwise (turning left), so a heading θ moves `(−sin θ, cos θ)` in (east, north), and the bearing to a point is `atan2(−east, north)`. A positive bearing error means "turn left".

3. **Measured scale, 3:2 by default.** Calibration holds forward for `nav.calibration.hold_s` (3 s ≈ 21 yd at 7 yd/s) and compares the map distance moved: `W = d / sqrt(dx² + (dy / a)²)` and `H = W / a`, with `d = run_speed · hold_s` and `a = nav.map_aspect` (1.5, the world-map canvas is 1002 × 668 and zone maps are drawn at one scale on both axes). If the bridge reports facing and the move is diagonal enough (|sin θ| and |cos θ| ≥ 0.3), both axes are measured (`W = d·|sin θ| / |dx|`, `H = d·|cos θ| / |dy|`) and the aspect is not assumed. A move shorter than `calibration.min_move_yd` (judged with `nav.default_map_yd`) counts as blocked: turn about 90° and retry, up to `calibration.attempts`, then navigation stops with the map id in the log. The result is cached in `data/map_scale.json`; `tools/map_scale.py` lists, sets and forgets entries (a wrong entry is fixed by forgetting it, which makes the next run recalibrate). This replaces the planned `tools/calibrate_zone.py`: calibration needs live input and runs inside the loop anyway.
   - Run speed is `nav.run_speed` (7 yd/s: caster and bear form, no speed buffs). Calibrating while slowed or in travel form gives a wrong scale.

4. **Facing.** The bridge's facing is used when it is available. Otherwise `FacingTracker` keeps the positions seen while forward has been held and no turn has run since; once they span ≥ 2 yd, the heading of that displacement is the facing. A turn of `t` ms changes the estimate by `±turn_rate·t` (dead reckoning) and clears the samples, so the next straight stretch corrects the drift. With no estimate at all, go-to first walks forward `nav.facing_probe_ms` (the spec's "moves forward briefly"). The estimate is dropped whenever navigation is paused (combat turns the player).

5. **Go to point.** One action per frame, by priority:
   1. arrived (distance ≤ radius): end a held forward, report arrived;
   2. bearing error above the stop angle (60°, 30° within 10 yd, to avoid orbiting the point) while forward is held: end forward;
   3. bearing error above 8° and no turn running: hold turn left/right for `|error| / turn_rate` (at least 40 ms);
   4. error below the stop angle and less than 0.4 s of the forward hold left: hold forward for `min(nav.forward_hold_ms, distance / run_speed)`, so the hold itself ends near the point and the bot does not overshoot by a whole hold.

   Turning while running is how players move; turning in place only happens for large errors.

6. **Movement holds extend.** `InputController.hold` used to skip a press on a key that is already down. A movement action on a held key now moves that key's release deadline to `now + hold_ms`, and a hold of 0 ms releases it at once (a 0 ms hold of a key that is not down does nothing). An extension sends no key event, so it does not count toward `safety.max_actions_per_min`; at most about 2 real presses per second come from navigation. This keeps forward down across refreshes (no stutter) and lets navigation stop exactly when it arrives or hands over to combat.

7. **Stuck.** While forward has been held for a whole `stuck.window_s` (2 s) and the player moved less than `stuck.min_move_yd` (1 yd), the player is stuck. Recovery steps, in order, one per stuck detection: jump (forward stays held), strafe left, strafe right (skipped while their keys are not set: the operator's Q and E are spells), step back for `stuck.step_ms` and turn about 45°. Any window with progress resets the count; after `stuck.attempts` steps without progress navigation stops with a log line.

8. **Routes.** `data/routes/<name>.json`: `{"name", "loop", "waypoints": [{"map", "x", "y"}]}`. The recorder adds a waypoint when the player has moved ≥ `spacing` yards from the last one (map scale from the cache, else `nav.default_map_yd` with a warning), and always when the map id changes. The follower uses `nav.waypoint_yd` for intermediate waypoints and `nav.arrival_yd` for the last one; it wraps on a looped route. If the player's map differs from the current waypoint's, it jumps to the nearest later waypoint on the player's map, or stops when there is none.

9. **Combat hand-over.** Navigation drives only when the combat loop is in `acquire`, the player is out of combat and the combat loop sent nothing this frame. On the first frame it may not drive, it ends a held forward (combat would otherwise run past the mob). On resume it drops the facing estimate and, on a route, picks the nearest of the next `nav.resume_lookahead` (5) waypoints, not the nearest overall, so a resume never cuts through a wall to a later part of the route. A looped route is a grind path, so the combat loop keeps Tabbing for targets; on a one-way route or a single point the combat loop only targets while the player is in combat. With `combat.enabled: false`, navigation stands still while the player is in combat.

10. **Replay.** Navigation reads the map scale cache and the route file, which can change after a session, so `session.json` stores both, and `tools/replay.py` hands them to the navigator. The navigator never writes the cache during a replay.

## Risks

- The 3:2 assumption is wrong for unusual maps (some micro-maps). Facing from the bridge fixes it; otherwise the bearing is skewed and travel curves but still converges, because the bearing is re-evaluated every frame.
- Turn rate is not measured: `nav.turn_rate_deg` (180°/s, WoW's keyboard turn speed). A wrong value makes dead-reckoned facing drift between straight stretches; with bridge facing it only costs an extra correction.
- Straight-line travel gets stuck on terrain. Routes are the answer for real paths; stuck recovery only gets the player off small obstacles.
