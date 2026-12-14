# Proposal

## Why

The project goal (QuestCompleeter) is to complete quests on the operator's own WotLK server. Once combat, navigation and the bridge exist, the remaining pieces are: knowing what each quest needs, reading quest progress from the client, and talking to quest NPCs. Because the operator runs the server, quest data (objectives, quest givers and enders, creature spawn points) can be exported straight from its world database instead of being scraped or hand-written.

## What Changes

- **Quest data export**: `tools/export_quests.py` reads the server's world DB (AzerothCore/TrinityCore schema: `quest_template`, `creature_queststarter`, `creature_questender`, `creature`, `creature_template`, `gameobject*`) and writes `data/quests/<zone>.json` with, per quest: giver, ender, objectives (kill N of creature X, collect N of item Y from creature/object Z) and the spawn points of the creatures/objects involved.
- **Quest log in the bridge**: the bridge addon gets a second record (sent on `QUEST_LOG_UPDATE`, alternating with the main record) listing up to 25 active quests with their id, completion flag and objective counters.
- **Dialogue helper in the addon**: on `GOSSIP_SHOW`/`QUEST_GREETING`/`QUEST_DETAIL`/`QUEST_PROGRESS`/`QUEST_COMPLETE`, the addon selects, accepts and turns in the quest the bot currently wants (passed in through a macro-set variable), and picks rewards by a configured rule. These quest dialogue API calls are allowed for addons in 3.3.5a.
- **Quest planner**: given a zone plan (an ordered list of quest ids from config), the brain runs `go to giver → accept → for each objective: travel to spawn area, kill/collect using the combat loop → go to ender → turn in`, re-checking progress from the bridge after every step.
- **NPC interaction**: target the NPC by name with a `/target` macro bound to a key, then interact. The interaction method is chosen in the design phase (see Open Questions).

## Capabilities

### New Capabilities

- `quests`: planning and executing quests from exported server data and bridge-reported progress.

## Impact

- **New**: `tools/export_quests.py`, `src/wowbot/quests/` (data model, planner), addon quest-log record and dialogue helper, config `quests.plan`, `quests.reward_rule`.
- **Depends on**: `add-addon-state-bridge`, `add-combat-loop`, `add-navigation`, `add-safety-controls`.
- **Out of scope**: escort quests, vehicle quests, dungeon/group quests, quests with scripted events. These are skipped and logged by the planner.

## Open Questions

- Server core and DB access: AzerothCore or TrinityCore, and connection details for the export tool (read-only user).
- NPC interaction in 3.3.5a: the client has no "interact with target" keybind. Options: (a) right-click the NPC's nameplate/model located by CV; (b) enable the `autointeract` (click-to-move) CVar and right-click via a mouse macro; (c) a server-side GM helper on the operator's own server. Decide by prototype.
- Item-collection objectives from game objects (herbs, chests): reuse CV detection (new class in the YOLO model) or rely on spawn coordinates plus the interact method above.
