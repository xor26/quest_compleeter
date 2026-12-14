# Proposal

## Why

Everything the bot knows today comes from computer vision over nameplates: where plates are, their reaction colour, and OCR'd names and levels. Combat, navigation and questing need much more: player health and mana, whether the player is in combat, the current target's health and whether it is dead, whether a spell is in range, cooldowns, the player's position and facing, and quest progress. Reading all of that from the screen with CV/OCR would be slow and fragile.

The bot runs against the operator's own WotLK 3.3.5a server, and the client allows custom Lua addons. An addon can read all of this through the normal UI API and paint it into a small strip of coloured pixels in a screen corner. The bot already captures the screen and can decode the strip in well under a millisecond. This is the standard, reliable way for an external program to read client state without touching game memory.

## What Changes

- **WoW addon `QuestCompleeterBridge`** (Interface 30300) in `addon/QuestCompleeterBridge/`: on every `OnUpdate` (throttled to ~30 Hz) it encodes a fixed record into a row of solid-colour blocks at the top-left of the screen.
- **Record contents (v1)**: magic + version, frame counter, checksum; player HP%, power%, power type, combat flag, dead/ghost, casting/channelling; target exists, reaction, dead, HP%, level, classification; GCD remaining; up to 8 configured spells' cooldown remaining and usability; in-range flag for the configured range-check spell; map position (x, y) and zone id; facing; last UI error code (e.g. "target not in front", "out of range"); free bag slots.
- **Decoder** `src/wowbot/perception/bridge.py`: finds the strip in the frame, verifies magic and checksum, and returns a typed `PlayerState`. A corrupt or missing strip yields `None`, never stale or guessed values.
- **GameState** gains `player: PlayerState | None`; the preview HUD shows HP/power/target HP/position from the bridge.
- **Install helper**: `tools/install_addon.py` copies the addon into the configured `Interface/AddOns` directory.

## Capabilities

### New Capabilities

- `game-state`: reading client state from the bridge addon.

## Impact

- **New**: `addon/QuestCompleeterBridge/*.lua|.toc`, `perception/bridge.py`, `tools/install_addon.py`, tests with synthetic strips.
- **Code**: `brain/state.py`, `loop.py`, `preview.py`, `config.py` (`bridge.enabled`, `bridge.spells`, `wow.addons_dir`).
- **Depends on**: nothing; works alongside the CV pipeline. **Required by**: `add-combat-loop`, `add-navigation`, `add-quest-automation`.
- **Out of scope**: reading game memory, packet inspection, server-side hooks.
