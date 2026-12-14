# Spec Delta

## ADDED Requirements

### Requirement: Quest database import
The import tool SHALL produce, for each quest in the requested zones and client, its giver, its ender, its objectives with required counts, its level, race, class and prerequisite limits, and the spawn coordinates of every creature or object an objective names, read only from a community quest database stored as static files, never from the game server or a website.

#### Scenario: Kill quest imported
- **WHEN** a quest in the database requires killing 8 of one creature
- **THEN** the imported entry names that creature, the count 8, and that creature's spawn coordinates by zone

#### Scenario: Client without data
- **WHEN** no configured source has data for the selected client
- **THEN** the import tool exits with an error naming the client, and the planner refuses to start

### Requirement: Quest progress from the client
The bot SHALL know each active quest's identity, completion flag and objective counters from the bridge, and SHALL treat that as the source of truth for progress. Where the client does not expose quest ids, the bot SHALL identify the quest by title and level against the database.

#### Scenario: Objective counter updates
- **WHEN** the player kills a quest creature
- **THEN** the decoded quest record shows the objective counter increased within one second

#### Scenario: Quest without id on 1.12.1
- **WHEN** the 1.12.1 client reports a quest by title and level only
- **THEN** the bot resolves it to the matching database quest, or marks it unknown and skips it if there is no single match

### Requirement: Quest execution
For each quest in the configured plan, the planner SHALL travel to the giver, accept the quest, complete each objective using navigation and the combat loop, travel to the ender, and turn the quest in, checking progress after every step.

#### Scenario: Kill quest completed
- **WHEN** the plan contains a kill quest whose giver and ender are reachable
- **THEN** the quest ends up turned in and the planner moves to the next quest

### Requirement: Plan validation
Before starting, the planner SHALL check every quest in the plan against the database's level, race, class and prerequisite limits and SHALL report the quests the character cannot take.

#### Scenario: Prerequisite missing
- **WHEN** a planned quest requires a quest that is neither completed nor earlier in the plan
- **THEN** the planner logs the missing prerequisite and skips that quest

### Requirement: Unsupported quests skipped
The planner SHALL skip, with a log line naming the reason, any quest whose objectives it cannot perform (escort, vehicle, group, scripted event).

#### Scenario: Escort quest in plan
- **WHEN** the plan contains an escort quest
- **THEN** it is not accepted and the log says it was skipped as an escort quest
