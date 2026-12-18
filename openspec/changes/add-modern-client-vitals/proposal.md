# Proposal

## Why

The operator now also plays on their own private server that runs a **modern client** (12.x, the "Midnight" addon API). On that client, health and power are **secret values**: addon code can pass them to UI widgets but may not do arithmetic, comparisons or boolean tests on them. The bridge's readers compute `UnitHealth / UnitHealthMax` in Lua, so on this client they fail, and the bot has no HP or power.

Reading the default unit frames with CV or OCR would work but costs frame time the bot does not have (the loop runs at ~10 fps). The client still offers a cheap path: `UnitHealthPercent` and `UnitPowerPercent` accept a **color curve** and return a color, which an addon can paint without ever seeing the number. The bot already captures the strip area, so a few extra colour blocks cost microseconds to decode.

The operator plays a **druid**, so the bot needs four values: the player's HP, the player's mana, the player's current form power (energy in cat form, rage in bear form), and the target's HP. It also needs to know which form is active, to know whether the form-power value is energy, rage, or absent.

## What Changes

- **Scope**: add a fourth client id, `modern` (12.x builds), for the operator's own private server only. Blizzard's official servers stay out of scope. `AGENTS.md`, `README.md` and `docs/bridge.md` are updated to say so.
- **Record v2**: v1 plus a shapeshift-form field (payload 62 sextets), plus a **vitals extension** of 4 curve-coloured blocks after the checksum block: player HP, player mana, player current power, target HP. In v2 the payload's numeric HP and power fields are reserved; the values come from the vitals blocks. v1 is unchanged and stays the format for 1.12.1, 2.4.3 and 3.3.5a.
- **Addon**: `compat/modern.lua` with readers that never touch a secret value (a field that is secret is reported unavailable), painting with `SetColorTexture`, screen-size lookup through `GetPhysicalScreenSize`, and the vitals blocks driven by `UnitHealthPercent` / `UnitPowerPercent` with color curves. `/qcb selftest` also exercises the curve path with known inputs.
- **Decoder**: decodes record v2 and the vitals blocks; `PlayerState` gains `mana_pct`, `form`, and `hp_pct` becomes optional. Vitals are floats (0-100) with about 0.4 % resolution.
- **Install tool**: `--client modern`, with the `.toc` Interface number taken from a new `wow.interface` setting (the exact build differs between 12.x servers).
- **Fallback** (only if the in-game test shows mana cannot be read in cat or bear form): read the druid's alternate mana bar under the player frame by counting filled pixels on one row.

## Capabilities

### Modified Capabilities

- `game-state`: supports a fourth client (`modern`, 12.x) and a record v2 with curve-coloured vitals and the shapeshift form.

## Impact

- **New**: `addon/QuestCompleeterBridge/compat/modern.lua`; vitals decoding and record v2 in `perception/bridge.py`; tests with synthetic v2 strips and a fake 12.x API (secret values modelled as opaque objects that raise on arithmetic).
- **Code**: `core/Bridge.lua` (paint and screen-size hooks the compat layer can override, vitals blocks), `core/Encoder.lua` (record v2), `tools/install_addon.py`, `config.py` (`wow.client` gains `modern`, new `wow.interface`), `brain/state.py`, `preview.py` HUD, consumers of `hp_pct` (now optional).
- **Docs**: `addon/README.md` (record v2 and vitals blocks, written first), `docs/bridge.md`, `AGENTS.md`, `README.md`.
- **Unchanged**: record v1 and the three older clients; their tests must keep passing untouched.
- **Out of scope**: Blizzard's official servers, absolute HP/mana numbers (percentages only), other classes' secondary resources (combo points, holy power and so on), auras.
