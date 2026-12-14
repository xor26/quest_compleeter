# Spec Delta

## ADDED Requirements

### Requirement: Zone scale
The navigator SHALL convert zone-relative positions to yards using a per-zone scale that it measures itself by moving the player at run speed for a known time, SHALL cache that scale per zone id, and SHALL NOT read server data or client game files for it.

#### Scenario: First visit to a zone
- **WHEN** navigation starts in a zone with no cached scale
- **THEN** the navigator runs the calibration move, stores the zone's scale, and then continues

#### Scenario: Calibration fails
- **WHEN** the calibration move is blocked and the position barely changes
- **THEN** the navigator retries in another direction and stops with a log line naming the zone after the configured number of failures

### Requirement: Facing
The navigator SHALL use the facing reported by the bridge when it is available, and SHALL otherwise estimate facing from the direction of the player's recent movement.

#### Scenario: Client without facing
- **WHEN** the bridge reports facing as unavailable
- **THEN** the navigator moves forward briefly and derives facing from the change in position before turning toward the target

### Requirement: Go to point
The navigator SHALL turn toward a target point in the current zone, move forward, and stop when the player is within the arrival radius.

#### Scenario: Travel to a spawn area
- **WHEN** the planner asks to go to a point 150 yards away in the same zone
- **THEN** the player ends within the arrival radius of that point

### Requirement: Route recording
The route recorder SHALL save a waypoint each time the player has moved at least the configured spacing since the last waypoint, and SHALL write the route to a named JSON file when recording ends.

#### Scenario: Operator walks a path
- **WHEN** the operator walks 200 yards with a 10-yard spacing
- **THEN** the saved route contains about 20 waypoints in walking order

### Requirement: Route following
The navigator SHALL turn toward the next waypoint, move forward, and advance to the following waypoint when the player is within the arrival radius, finishing at the last waypoint of a one-way route or wrapping on a looped route.

#### Scenario: Arrive at waypoint
- **WHEN** the player comes within the arrival radius of the current waypoint
- **THEN** the next waypoint becomes current

### Requirement: Stuck recovery
When the player moves less than the configured distance over the configured time while moving forward, the navigator SHALL try its recovery steps in order and SHALL stop navigation after the configured number of failed attempts.

#### Scenario: Blocked by a wall
- **WHEN** position stops changing while forward is held
- **THEN** jump, strafe and step-back are tried in turn, and navigation stops with a log line if none frees the player

### Requirement: Pause for combat
Navigation SHALL pause while the combat state machine is not idle and SHALL resume toward the same target point or the nearest remaining waypoint afterwards.

#### Scenario: Pulled on the road
- **WHEN** a mob attacks during travel
- **THEN** movement stops, combat runs, and travel resumes after the fight
