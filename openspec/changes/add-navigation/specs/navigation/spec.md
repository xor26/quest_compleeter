# Spec Delta

## ADDED Requirements

### Requirement: Map scale
The navigator SHALL convert map positions to yards using a per-map scale that it measures itself by moving the player at run speed for a known time, SHALL cache that scale per map id, and SHALL NOT read server data or client game files for it.

#### Scenario: First visit to a map
- **WHEN** navigation starts on a map with no cached scale
- **THEN** the navigator runs the calibration move, stores the map's scale, and then continues

#### Scenario: Calibration fails
- **WHEN** the calibration move is blocked and the position barely changes
- **THEN** the navigator turns and retries, and stops with a log line naming the map after the configured number of failures

### Requirement: Facing
The navigator SHALL use the facing reported by the bridge when it is available, and SHALL otherwise estimate facing from the direction of the player's recent movement.

#### Scenario: Client without facing
- **WHEN** the bridge reports facing as unavailable
- **THEN** the navigator moves forward briefly and derives facing from the change in position before turning toward the target

### Requirement: Go to point
The navigator SHALL turn toward a target point on the current map, move forward, and stop when the player is within the arrival radius.

#### Scenario: Travel to a point
- **WHEN** navigation is asked to go to a point 150 yards away on the same map
- **THEN** the player ends within the arrival radius of that point and forward is no longer held

#### Scenario: Point on another map
- **WHEN** the target point's map id differs from the player's
- **THEN** navigation stops with a log line and sends no movement

### Requirement: Route recording
The route recorder SHALL save a waypoint each time the player has moved at least the configured spacing since the last waypoint or the map id changed, and SHALL write the route to a named JSON file when recording ends.

#### Scenario: Operator walks a path
- **WHEN** the operator walks 200 yards with a 10-yard spacing
- **THEN** the saved route contains about 20 waypoints in walking order

### Requirement: Route following
The navigator SHALL go to the current waypoint and advance to the following waypoint when the player is within the waypoint radius, finishing at the last waypoint of a one-way route or wrapping on a looped route.

#### Scenario: Arrive at waypoint
- **WHEN** the player comes within the waypoint radius of the current waypoint
- **THEN** the next waypoint becomes current

#### Scenario: Looped route
- **WHEN** the player reaches the last waypoint of a looped route
- **THEN** the first waypoint becomes current

### Requirement: Stuck recovery
When the player moves less than the configured distance over the configured time while forward is held, the navigator SHALL try its recovery steps in order and SHALL stop navigation after the configured number of failed attempts.

#### Scenario: Blocked by a wall
- **WHEN** position stops changing while forward is held
- **THEN** jump, strafe (when its keys are set) and step-back are tried in turn, and navigation stops with a log line if none frees the player

### Requirement: Pause for combat
Navigation SHALL move the player only while the combat loop is looking for a target and the player is out of combat, SHALL release a held forward key when it stops driving, and SHALL resume toward the same point or the nearest of the next waypoints afterwards.

#### Scenario: Pulled on the road
- **WHEN** a mob attacks during travel
- **THEN** forward is released, combat runs, and travel resumes after the fight

#### Scenario: Grinding along a looped route
- **WHEN** the bot follows a looped route and a hostile plate comes into view
- **THEN** the combat loop may target and pull it, and travel continues after the fight

#### Scenario: Travelling on a one-way route
- **WHEN** the bot follows a one-way route or goes to a single point and is not in combat
- **THEN** the combat loop does not press the target key
