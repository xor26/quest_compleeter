# Bridge addon: setup, use and troubleshooting

The bridge gives the bot exact player state without reading process memory and
without any data from the server. A small addon, `QuestCompleeterBridge`, paints
the state into a row of coloured squares at the top-left of the game window.
The bot captures the screen as usual and decodes that row every frame.

```
WoW client ── addon paints strip (30 Hz) ──▶ screen ── capture ──▶ perception/bridge.py ──▶ GameState.player
```

The bridge supports one client: the modern 12.x client on the operator's own
private server (not Blizzard's official servers). On 12.x, health and power
are *secret values*: addon code may not compute with them. The addon paints
them through the client's colour curves instead, as four "vitals" blocks after
the record (record version 3, 27 blocks, 108 px).

Related files:

| Path | What it is |
|---|---|
| `addon/QuestCompleeterBridge/` | addon source: `Encoder.lua`, `Readers.lua`, `Vitals.lua`, `Bridge.lua` |
| `addon/README.md` | the strip format (single source of truth: blocks, header, mask, payload, vitals, error codes) |
| `tools/install_addon.py` | installs the addon |
| `src/wowbot/perception/bridge.py` | decoder, `BridgeReader`, `PlayerState`, HUD text |
| `configs/settings.yaml` | `wow:` and `bridge:` sections |
| `openspec/specs/game-state/spec.md` | requirements |
| `openspec/changes/modern-only-bridge/` | the current format's design and the open live checks |
| `tests/test_bridge.py`, `tests/test_bridge_addon.py` | decoder tests; the real addon Lua run under lupa against a fake 12.x API |

Status (2026-12-18): implemented and tested offline against a fake 12.x API;
**not yet verified in the real client** (change `modern-only-bridge`, tasks 5.x).

---

## 1. Prerequisites

- The game runs **windowed or borderless**, not exclusive fullscreen (the
  capture can't see exclusive fullscreen).
- Gamma, brightness and contrast at the client's **defaults**, and no
  ReShade/colour filters or HDR. Decoding tolerates only ±1 per colour channel
  in the record and ±4 in the vitals blocks (see 6).
- The top-left of the game window is not covered by another addon frame. The
  strip draws at `TOOLTIP` strata, but other addons may draw at that strata too.
- Python environment set up as in the main README (`pip install -e ".[dev]"`).

## 2. Configure

Edit `configs/settings.yaml`:

```yaml
wow:
  interface: 120001                          # the client's Interface number (see below)
  addons_dir: "<client folder>/Interface/AddOns"
  locale: enUS                               # client language (zone name table)

bridge:
  enabled: true
  spells: ["Wrath", "Moonfire", "Rejuvenation"]  # ≤ 8, exact spellbook names in the client's language, rotation order
  gcd_spell: "Rejuvenation"     # a spell with no cooldown of its own; its cooldown = the GCD
  range_spell: "Wrath"          # in-range check; defaults to spells[0] if null
  block_px: 4                   # square size in screen px (strip = 27 × block_px wide)
  offset: [0, 0]                # strip offset from the window's top-left, px
  search: [400, 120]            # top-left area of the captured frame searched for the strip
  offline_after_frames: 5
  stale_s: 1.0
  curve_full_scale: 100         # 100 or 1: the range UnitHealthPercent returns (see 4)
```

The Interface number is the one the client reports:
`/dump select(4, GetBuildInfo())`.

Notes per field:

- **spells**: names must match the spellbook exactly, in the client's
  language. An unknown name reports no cooldown for that slot. The order is the
  order of `PlayerState.spells`.
- **gcd_spell**: a remaining cooldown ≤ 1.5 s on this spell counts as the GCD.
  Leave it null and `gcd_s` is `None`.
- **block_px / offset / search**: the strip must fall inside `search`
  (measured in captured-frame pixels after `capture.downscale`). If you move it
  with `offset`, grow `search` to cover `offset + 27 × block_px`.
- `capture.region` should be `window` (or a region starting at the game
  window's top-left). If you capture a whole monitor and the window is not at
  the monitor's top-left, the strip is outside `search`.

Every config change that the addon needs (spells, gcd/range, block size,
offset, zones, curve full scale) requires **re-running the installer and
`/reload`** in game. `search`, `offline_after_frames` and `stale_s` are
bot-side only.

## 3. Install

```powershell
python tools/install_addon.py --addons-dir "<client folder>\Interface\AddOns" --interface 120001
```

Without `--addons-dir` / `--interface` it uses `wow.addons_dir` /
`wow.interface`. Options: `--config <settings.yaml>`, `--zones <name→id JSON>`,
`--selftest` (start with the test pattern on).

What it does:

1. Deletes any existing `AddOns/QuestCompleeterBridge` folder (including the
   `core/` and `compat/` folders of installs made before record version 3).
2. Copies `Encoder.lua`, `Readers.lua`, `Vitals.lua`, `Bridge.lua`.
3. Writes `QuestCompleeterBridge.toc` with the Interface number and the load
   order `Config.lua, Encoder.lua, Readers.lua, Vitals.lua, Bridge.lua`.
4. Writes `Config.lua` (`QCB_Config = {...}`) from the `bridge` settings.
   Don't edit it by hand: it is overwritten on every install.
5. Zone table: reads `data/questdb/zones_<locale>.json` if present. Nothing
   writes that file yet, so for now it prints a note and zone id is always 0.

## 4. Verify in game

1. Start the client. On the character screen, open **AddOns** and make sure
   `QuestCompleeterBridge` is enabled. If it shows "out of date", the
   Interface number is wrong: fix `wow.interface` and reinstall.
2. Log in. A 108 × 4 px (at default `block_px`) strip of coloured squares
   appears at the very top-left.
3. Type `/qcb`. Chat prints e.g.
   `QCB running, record 1234, 27 blocks, hp raw 100, full scale 100`.
   Run it twice: the record number must increase. Other states:
   `error 1` (Lua error; the message was printed once in chat),
   `error 2` (not a 12.x client), `error 3` (no `Config.lua`: reinstall),
   `self-test`. `, vitals error: …` names the last vitals call that failed.
4. **Curve full scale**: out of combat at full health, `hp raw` is `100` (set
   `curve_full_scale: 100`) or `1` (set `1`), then reinstall. In combat it
   reads `hp raw secret`.
5. Type `/qcb selftest` to turn the test pattern on.
6. Start the bot in dry-run: `python main.py`. The preview HUD's bridge line
   must read `bridge: SELFTEST OK`. It is OK only if the record decodes exactly
   and the four vitals blocks read 0, 20, 60 and 100 %. If it reads
   `SELFTEST BAD`, colours are off: check gamma, filters and HDR.
7. `/qcb selftest` again to go back to live data. The HUD shows, for example:
   `hp 100%  bear  mana 87.1%  rage 12.2%  tgt 45.1%  xy 42.1,63.0 z0  COMBAT`
8. Compare with the game UI: HP/mana/rage/energy while taking damage, casting
   and shifting forms, target HP, a spell's cooldown, out-of-range vs in-range,
   and map coordinates (open the world map: `xy` is the map position × 100).

The live acceptance checks are tasks 5.1-5.4 of `modern-only-bridge`.
Record results in that change's `design.md`.

## 5. Use it from code

The loop does this already when `bridge.enabled` is true (`src/wowbot/loop.py`):

```python
from wowbot.perception.bridge import BridgeReader, hud_text

reader = BridgeReader.from_config(cfg.bridge)
reading = reader.read(frame_bgr, ts)   # once per captured frame
state = GameState(..., player=reading.player)
```

`BridgeReading`:

| field | meaning |
|---|---|
| `status` | `ok`, `selftest_ok`, `selftest_bad`, `missing`, `bad_checksum`, `bad_header`, `addon_error`, `stale` |
| `player` | `PlayerState` or `None`. `None` on any non-`ok` frame. Never the last good value. |
| `online` | `False` after `offline_after_frames` bad frames, immediately on `addon_error` / `stale` |
| `detail` | human-readable reason |

`PlayerState` (all `None` fields mean *unavailable*, never zero):

| field | type | source |
|---|---|---|
| `counter` | int (wraps at 4096) | record |
| `hp_pct`, `mana_pct`, `power_pct` | float 0-100, 0.4 % steps | vitals blocks; `None` when a block is black or damaged |
| `power_type` | `mana/rage/focus/energy/runic_power/lunar_power` | record; says what `power_pct` is |
| `form` | `caster/cat/bear/travel/aquatic/flight/moonkin/treant/other` | record (`GetShapeshiftFormID`) |
| `level`, `in_combat`, `dead`, `ghost` | always present (`level` 0, flags false if secret) | record |
| `casting`, `channeling` | bool | record, when not secret |
| `target` | `TargetState` or `None` = no target | record + vitals slot 3; the whole block is unavailable if any target field is secret |
| `in_range` | bool | record (`C_Spell.IsSpellInRange` with `range_spell`) |
| `gcd_s` | seconds | with `gcd_spell` |
| `spells[i].cooldown_s`, `spells[i].usable` | seconds, bool | `C_Spell`, when not secret |
| `map_x`, `map_y` | 0..1 zone map | `C_Map` |
| `zone_id` | zone id, 0 = unknown | 0 until a zone table exists |
| `facing` | radians 0..2π | `GetPlayerFacing`, when not secret |
| `ui_error`, `ui_error_seq` | last error name, sequence | `UI_ERROR_MESSAGE` |
| `free_bag_slots` | int | `C_Container` |

Druid: `power_type` and `power_pct` follow the form (energy in cat form, rage
in bear form, mana otherwise); `mana_pct` is read separately and should stay
valid in forms (to be confirmed in game, task 5.2; if not, the fallback is
task 5.3).

`TargetState`: `hp_pct`, `level` (`None` unknown, `-1` = `??`),
`reaction` (1-3 hostile, 4 neutral, 5-8 friendly; `.hostile`), `dead`,
`tapped_by_other`, `is_player`, `classification`.

`ui_error` names: `not_in_front`, `out_of_range`, `line_of_sight`,
`no_power`, `moving`, `inventory_full`, `not_ready`, `invalid_target`,
`no_target`, `target_dead`, `other`. To react to a *new* error, compare
`ui_error_seq` with the previous frame's value. `ui_error` alone is sticky.

Rules for consumers:

- Check `reading.online` / `player is not None` before acting. When the
  bridge is offline, stop acting on player state and don't guess from old
  values.
- Check a field for `None` before using it: any field except level and the
  combat/dead/ghost flags can become unavailable when the client makes it
  secret.
- Cooldowns and GCD are in 0.1 s steps; vitals in 0.4 % steps.

## 6. Troubleshooting

| HUD / symptom | Cause | Fix |
|---|---|---|
| `bridge: disabled` | `bridge.enabled: false` | enable it |
| `BRIDGE OFFLINE: MISSING` | strip not in the search area | game not visible or minimised; `capture.region` doesn't start at the window's top-left; `offset` outside `search`; addon not loaded (`/qcb` unknown) |
| `BAD CHECKSUM` / `SELFTEST BAD` | colours altered | default gamma/brightness/contrast, no ReShade/HDR/night light, no overlay over the corner; avoid heavy `capture.downscale` |
| `BAD HEADER (record version 1/2, reinstall the addon)` | an addon from before record version 3 is installed | reinstall, `/reload` |
| `ADDON ERROR (lua error)` | Lua error in the update | the message is printed once in chat; fix and `/reload` |
| `ADDON ERROR (not a 12.x client)` | installed into another game client (chat also prints `needs a 12.x client …` at login) | install into the 12.x client's AddOns folder |
| `ADDON ERROR (no config)` | `Config.lua` missing | reinstall with the installer, don't copy the source folder |
| `STALE` | strip visible but counter frozen > `stale_s` | game paused/hidden, loading screen, or the addon stopped updating (`/qcb`) |
| `hp ?` / `mana ?` while the rest decodes | that vitals block failed its check, or the client call failed | `/qcb` shows `vitals error: …`; check colours; check `curve_full_scale` |
| spell cooldown always 0 / `None` | name doesn't match the spellbook, or the value is secret | exact name, client language, then reinstall and `/reload` |
| `z0` | no zone table yet | expected until a zone table exists |
| strip not exactly 4 px squares | UI scale | the addon cancels UI scale using `GetPhysicalScreenSize()` and re-applies on `UI_SCALE_CHANGED` / `DISPLAY_SIZE_CHANGED`. The decoder also tolerates scaled strips. |

Record blocks need every channel within ±1 of the painted value. 64 levels per
channel are about 4 apart, so larger errors fail the checksum and the frame is
dropped rather than misread. Vitals blocks are checked by their own rule
(R + G = 255 and the slot marker in B, each within ±4); a failing block reads
as unset, never as a wrong value.

## 7. Changing the addon or the format

- `addon/README.md` is the format's single source of truth. Change it first,
  then the Lua encoder (`Bridge.lua`, `Vitals.lua`) and the Python decoder
  (`perception/bridge.py`) together. Bump the record version when the layout
  changes.
- Lua is plain Lua 5.1 (the client's Lua). Two rules, checked by the lint in
  `tests/test_bridge_addon.py`:
  - never call `UnitHealth`, `UnitHealthMax`, `UnitPower` or `UnitPowerMax`:
    they return secret values; health and power go through the vitals curves;
  - paint with `SetColorTexture`, not `SetTexture`; use `_G`, not `getglobal`.
- Any value that may be secret must be checked with `QCB.Secret` / `QCB.Plain`
  **before** it is compared, tested (`if v`, `v and …`, `v or …`) or used in
  arithmetic. The fake API can trap arithmetic and ordering, but not boolean
  tests, so review those by hand.
- Run the tests: `pytest tests/test_bridge.py tests/test_bridge_addon.py`. The
  addon tests run the real Lua under Lua 5.1 (`lupa`, in the `dev` extra)
  against a fake 12.x API with secret values and decode the result.
- Then: `ruff check .`, and test in the real client.
