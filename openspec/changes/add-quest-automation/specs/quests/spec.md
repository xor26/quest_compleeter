# Spec Delta

## ADDED Requirements

### Requirement: Quest data export
The export tool SHALL produce, for each quest in the requested zones, its giver, its ender, its objectives with required counts, and the spawn points of every creature or object an objective names, read from the server's world database.

#### Scenario: Kill quest exported
- **WHEN** a quest requires killing 8 of one creature
- **THEN** the exported entry names that creature, the count 8, and that creature's spawn points

### Requirement: Quest progress from the client
The bot SHALL know each active quest's id, completion flag and objective counters from the bridge, and SHALL treat that as the source of truth for progress.

#### Scenario: Objective counter updates
- **WHEN** the player kills a quest creature
- **THEN** the decoded quest record shows the objective counter increased within one second

### Requirement: Quest execution
For each quest in the configured plan, the planner SHALL travel to the giver, accept the quest, complete each objective using navigation and the combat loop, travel to the ender, and turn the quest in, checking progress after every step.

#### Scenario: Kill quest completed
- **WHEN** the plan contains a kill quest whose giver and ender are reachable
- **THEN** the quest ends up turned in and the planner moves to the next quest

### Requirement: Unsupported quests skipped
The planner SHALL skip, with a log line naming the reason, any quest whose objectives it cannot perform (escort, vehicle, group, scripted event).

#### Scenario: Escort quest in plan
- **WHEN** the plan contains an escort quest
- **THEN** it is not accepted and the log says it was skipped as an escort quest
