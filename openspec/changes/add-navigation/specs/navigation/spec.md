# Spec Delta

## ADDED Requirements

### Requirement: World coordinates
The navigator SHALL convert the bridge's zone-relative position to yards using exported zone bounds, and SHALL refuse to navigate in a zone with no known bounds.

#### Scenario: Unknown zone
- **WHEN** the player is in a zone missing from the zone table
- **THEN** navigation stops with a log line naming the zone id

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
Navigation SHALL pause while the combat state machine is not idle and SHALL resume from the nearest remaining waypoint afterwards.

#### Scenario: Pulled on the road
- **WHEN** a mob attacks during travel
- **THEN** movement stops, combat runs, and travel resumes from the nearest waypoint after the fight
