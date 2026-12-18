# Proposal

## Why

The project goal (QuestCompleeter) is to complete quests on the operator's own private server with the modern 12.x client. Once combat, navigation and the bridge exist, the remaining pieces are: knowing what each quest needs and where, reading quest progress from the client, and talking to quest NPCs.

The bot must not read anything from the server. Quest knowledge comes from a **community quest database** shipped as static data, and progress comes from the client through the bridge.

## What Changes

- **Quest database import**: `tools/import_questdb.py` converts a community quest database into `data/questdb/` JSON: per quest its giver and ender (NPC or object, with coordinates), objectives (kill N of creature X, collect N of item Y and which creatures/objects drop it), level range, race/class limits and prerequisite quests; per creature/object its spawn coordinates by zone. The importer sits behind a `QuestSource` interface so more sources can be added.
- **Data source**: open (see Open Questions). The source must be offline, with a licence that allows reuse, and its quests must match the content of the operator's 12.x server. pfQuest (MIT) was the first choice while the old clients were supported; it ships Classic and TBC data only, so it fits only if the server runs that content.
- **Wowhead is not a source.** It has no API, it works to block automated parsing, and its terms of use could not be confirmed to allow bulk reuse. The operator can still use it by hand to look things up.
- **Quest log in the bridge**: the bridge addon gets a second record (sent on `QUEST_LOG_UPDATE`, alternating with the main record) listing up to 25 active quests with their quest id (`C_QuestLog`), completion flag and objective counters, each checked for secret values like the other fields.
- **Dialogue helper in the addon**: on gossip and quest frame events, the addon selects, accepts and turns in the quest the bot currently wants (passed in through a macro-set variable) and picks rewards by a configured rule.
- **Quest planner**: given a zone plan (an ordered list of quest ids from config, checked against level, race, class and prerequisites from the database), the brain runs `go to giver → accept → for each objective: travel to the spawn area, kill/collect using the combat loop → go to ender → turn in`, re-checking progress from the bridge after every step.
- **NPC interaction**: target the NPC by name with a `/target` macro bound to a key, then interact. The interaction method is chosen in the design phase.

## Capabilities

### New Capabilities

- `quests`: planning and executing quests from a community quest database and bridge-reported progress.

## Impact

- **New**: `tools/import_questdb.py` (with `QuestSource` and an adapter for the chosen source), `data/questdb/`, `src/wowbot/quests/` (data model, planner), addon quest-log record and dialogue helper, config `quests.plan`, `quests.reward_rule`, `quests.source`, `wow.locale`.
- **Zones**: the bridge reports the `uiMapID` its position is relative to (record v4, `add-navigation`). The importer writes a `uiMapID` → database zone table (`data/questdb/maps.json`), used in Python; the addon needs no zone name table.
- **Licence**: the chosen source's copyright and licence notice are kept next to the imported data in `data/questdb/`.
- **Depends on**: `add-addon-state-bridge`, `add-combat-loop`, `add-navigation`, `add-safety-controls`.
- **Out of scope**: reading the server database or any server-side data, scraping websites, escort quests, vehicle quests, dungeon/group quests, quests with scripted events. These are skipped and logged by the planner.

## Open Questions

- Quest data source: which content the operator's 12.x server runs, and which open quest database (licence allows reuse) matches it; record the choice in `design.md`.
- NPC interaction: the 12.x client has an "Interact with Target" keybind (the combat loop's loot key already uses it). Options: (a) that keybind after `/target`; (b) right-click the NPC's nameplate/model located by CV. Decide by prototype.
- Item-collection objectives from game objects (herbs, chests): use the database's object coordinates plus the interact method above, or add a YOLO class.
- How well the community data matches the operator's servers: spawns can differ on a modified server. The planner treats database coordinates as a search area, not an exact spot.
