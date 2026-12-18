# Spec Delta

## ADDED Requirements

### Requirement: Map id of the position
The bridge SHALL report, with the map position, the id of the map the position is relative to (the client's `uiMapID` for the player), and SHALL report it as unavailable when the position is unavailable. The record version SHALL change whenever the meaning of a field changes.

#### Scenario: Walking into a city
- **WHEN** the player walks from a zone into a city that has its own map
- **THEN** the decoded map id changes to the city's map id and the position is relative to that map

#### Scenario: Addon of an older record version
- **WHEN** the installed addon still paints the record version from before the map id
- **THEN** the reading is reported as a bad header with a reinstall hint, not as a position without a map
