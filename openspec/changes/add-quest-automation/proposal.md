# Proposal

## Why

The project goal (QuestCompleeter) is to complete quests on the operator's own servers with the 1.12.1, 2.4.3 and 3.3.5a clients. Once combat, navigation and the bridge exist, the remaining pieces are: knowing what each quest needs and where, reading quest progress from the client, and talking to quest NPCs.

The bot must not read anything from the server. Quest knowledge comes from a **community quest database** shipped as static data, and progress comes from the client through the bridge.

## What Changes

- **Quest database import**: `tools/import_questdb.py` converts a community quest database into `data/questdb/<client>/` JSON: per quest its giver and ender (NPC or object, with coordinates), objectives (kill N of creature X, collect N of item Y and which creatures/objects drop it), level range, race/class limits and prerequisite quests; per creature/object its spawn coordinates by zone. The importer sits behind a `QuestSource` interface so more sources can be added.
- **First source: pfQuest** (MIT licence). Its database ships as Lua tables inside the addon and covers Classic (from the VMaNGOS project) and The Burning Crusade (from CMaNGOS). It targets exactly the 1.12.1 and 2.4.3 clients. The importer parses the Lua tables offline; nothing runs in the game.
- **WotLK data**: pfQuest's README says it runs on 3.3.5a but does not ship WotLK data. A second source for 3.3.5a is chosen in the design phase (see Open Questions). Until then the 3.3.5a client is supported for combat and navigation but not for quest planning.
- **Wowhead is not a source.** It has no API, it works to block automated parsing, its terms of use could not be confirmed to allow bulk reuse, and its Classic pages describe Blizzard's current Classic clients rather than 1.12.1/2.4.3/3.3.5a. The operator can still use it by hand to look things up.
- **Quest log in the bridge**: the bridge addon gets a second record (sent on `QUEST_LOG_UPDATE`, alternating with the main record) listing up to 25 active quests with an identifier, completion flag and objective counters. 2.4.3 and 3.3.5a give the quest id through the quest link; 1.12.1 has no quest links, so its compat layer sends title + level and the bot matches them against the database.
- **Dialogue helper in the addon**: on gossip and quest frame events, the addon selects, accepts and turns in the quest the bot currently wants (passed in through a macro-set variable) and picks rewards by a configured rule. Implemented per client in the bridge's compat layer.
- **Quest planner**: given a zone plan (an ordered list of quest ids from config, checked against level, race, class and prerequisites from the database), the brain runs `go to giver → accept → for each objective: travel to the spawn area, kill/collect using the combat loop → go to ender → turn in`, re-checking progress from the bridge after every step.
- **NPC interaction**: target the NPC by name with a `/target` macro bound to a key, then interact. The interaction method is chosen in the design phase.

## Capabilities

### New Capabilities

- `quests`: planning and executing quests from a community quest database and bridge-reported progress.

## Impact

- **New**: `tools/import_questdb.py` (with `QuestSource` and a pfQuest adapter), `data/questdb/`, `src/wowbot/quests/` (data model, planner), addon quest-log record and dialogue helper, config `quests.plan`, `quests.reward_rule`, `quests.source`, `wow.locale`.
- **Bridge**: the zone key becomes the database zone id, resolved in the addon from the zone name (`GetRealZoneText()`) through a name → id table the install tool writes from the imported database for the client's locale. The same key then means the same zone on all three clients.
- **Licence**: pfQuest is MIT. Its copyright and licence notice are kept next to the imported data in `data/questdb/`.
- **Depends on**: `add-addon-state-bridge`, `add-combat-loop`, `add-navigation`, `add-safety-controls`.
- **Out of scope**: reading the server database or any server-side data, scraping websites, escort quests, vehicle quests, dungeon/group quests, quests with scripted events. These are skipped and logged by the planner.

## Open Questions

- WotLK (3.3.5a) quest data: candidates are community ports of pfQuest for 3.3.5a, or another open quest database with 3.3.5a data. Pick one whose licence allows reuse and whose data matches the 3.3.5a client; record the choice in `design.md`.
- NPC interaction in these clients: there is no "interact with target" keybind. Options: (a) right-click the NPC's nameplate/model located by CV; (b) enable the click-to-move `autointeract` CVar (where the client has it) and right-click via a mouse macro. Decide by prototype on each client.
- Item-collection objectives from game objects (herbs, chests): use the database's object coordinates plus the interact method above, or add a YOLO class.
- How well the community data matches the operator's servers: spawns can differ on a modified server. The planner treats database coordinates as a search area, not an exact spot.
