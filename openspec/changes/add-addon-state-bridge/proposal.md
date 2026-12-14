# Proposal

## Why

Everything the bot knows today comes from computer vision over nameplates: where plates are, their reaction colour, and OCR'd names and levels. Combat, navigation and questing need much more: player health and mana, whether the player is in combat, the current target's health and whether it is dead, whether a spell is in range, cooldowns, the player's position and facing, and quest progress. Reading all of that from the screen with CV/OCR would be slow and fragile.

The bot runs against the operator's own servers, and the operator wants to use it with **three game versions**, not one: Classic (1.12.1), The Burning Crusade (2.4.3) and Wrath of the Lich King (3.3.5a). All three clients allow custom Lua addons. An addon can read the player's state through the normal UI API and paint it into a small strip of coloured pixels in a screen corner. The bot already captures the screen and can decode the strip in well under a millisecond. This is the standard, reliable way for an external program to read client state without touching game memory.

The three clients differ in Lua version (5.0 in 1.12.1, 5.1 in the others) and in which UI API functions exist. The bridge is therefore designed as **one shared core plus a thin compatibility layer per client**, and **one record format** that the bot decodes the same way whichever client drew it.

## What Changes

- **WoW addon `QuestCompleeterBridge`** in `addon/QuestCompleeterBridge/`:
  - `core/`: strip frame, encoder, checksum, throttled update (~30 Hz), error handling. Written in the Lua subset that runs on both Lua 5.0 and 5.1.
  - `compat/vanilla.lua`, `compat/tbc.lua`, `compat/wotlk.lua`: each implements the same small set of reader functions (`ReadPlayer`, `ReadTarget`, `ReadCooldowns`, `ReadRange`, `ReadPosition`, `ReadFacing`, `ReadBags`, ...) with that client's API.
  - One `.toc` template; the install tool writes the `.toc` for the chosen client (Interface `11200`, `20400` or `30300`) and copies only that client's compat file.
- **Record v1 (same layout for every client)**: magic + version, **client id**, **availability mask** (which fields this client could fill), frame counter, checksum; player HP%, power%, power type, combat flag, dead/ghost, casting/channelling; target exists, reaction, dead, tapped, HP%, level, classification; GCD remaining; up to 8 configured spells' cooldown remaining and usability; in-range flag; map position (x, y) and zone key; facing; last UI error code; free bag slots. A field the client cannot provide is flagged unavailable in the mask, never sent as zero.
- **Decoder** `src/wowbot/perception/bridge.py`: finds the strip in the frame, verifies magic and checksum, and returns a typed `PlayerState` with `client` set and unavailable fields as `None`. A corrupt or missing strip yields `None`, never stale or guessed values.
- **GameState** gains `player: PlayerState | None`; the preview HUD shows client, HP/power/target HP/position and bridge status.
- **Install helper**: `tools/install_addon.py --client vanilla|tbc|wotlk --addons-dir <path>` assembles and copies the addon for that client. It can be run once per installed client.

## Capabilities

### New Capabilities

- `game-state`: reading client state from the bridge addon on the 1.12.1, 2.4.3 and 3.3.5a clients.

## Impact

- **New**: `addon/QuestCompleeterBridge/` (core, compat per client, `.toc` template, `README.md` with the record layout), `perception/bridge.py`, `tools/install_addon.py`, tests with synthetic strips for each client id.
- **Code**: `brain/state.py`, `loop.py`, `preview.py`, `config.py` (`bridge.enabled`, `bridge.spells`, `wow.client`, `wow.addons_dir`).
- **Depends on**: nothing; works alongside the CV pipeline. **Required by**: `add-combat-loop`, `add-navigation`, `add-quest-automation`. Those changes must read client-specific fields through `PlayerState` and handle `None` (for example facing, which older clients may not expose; see design).
- **Zone key**: the database zone id from `add-quest-automation`'s quest database, resolved in the addon from the zone name, so the same key means the same zone on every client. Navigation and quests read nothing from the server or the client's game files.
- **Out of scope**: Blizzard's official servers and their current clients (Classic Era, Anniversary, Burning Crusade Classic, Wrath Classic and later). The bot is for the operator's own servers only. Also out of scope: Cataclysm and later expansions, reading game memory, packet inspection, server-side hooks.
