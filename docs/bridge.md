# Bridge addon: setup, use and troubleshooting

The bridge gives the bot exact player state without reading process memory and
without any data from the server. A small addon, `QuestCompleeterBridge`, paints
the state into a row of coloured squares at the top-left of the game window.
The bot captures the screen as usual and decodes that row every frame.

```
WoW client ── addon paints strip (30 Hz) ──▶ screen ── capture ──▶ perception/bridge.py ──▶ GameState.player
```

Supported clients, on the operator's own servers only (not Blizzard's official
servers):

| `wow.client` | Client | Build | Lua | Interface |
|---|---|---|---|---|
| `vanilla` | 1.12.1 | 5875 | 5.0 | 11200 |
| `tbc` | 2.4.3 | 8606 | 5.1 | 20400 |
| `wotlk` | 3.3.5a | 12340 | 5.1 | 30300 |
| `modern` | 12.x (private server) | set by the server | 5.1 | `wow.interface` |

On `modern`, health and power are *secret values*: addon code may not compute
with them. The addon paints them through the client's colour curves instead,
as four extra "vitals" blocks (record v2, 31 blocks, 124 px). See
[Modern client](#8-modern-client-12x) below.

Related files:

| Path | What it is |
|---|---|
| `addon/QuestCompleeterBridge/` | addon source: `core/` shared, `compat/<client>.lua` per client |
| `addon/README.md` | the strip format (single source of truth: blocks, header, mask, payload, error codes) |
| `tools/install_addon.py` | assembles and installs the addon for one client |
| `src/wowbot/perception/bridge.py` | decoder, `BridgeReader`, `PlayerState`, HUD text |
| `configs/settings.yaml` | `wow:` and `bridge:` sections |
| `openspec/specs/game-state/spec.md` | requirements |
| `openspec/changes/archive/2026-12-15-add-addon-state-bridge/design.md` | design decisions, per-client API table |
| `tests/test_bridge.py`, `tests/test_bridge_addon.py` | decoder tests; real addon Lua run under lupa per client |

Status (2026-12-15): implemented and tested offline. **Not yet verified in a
real client** (archived task 3.1). Treat the per-client API assumptions in the
design as unconfirmed until that check is done.

---

## 1. Prerequisites

- The game runs **windowed or borderless**, not exclusive fullscreen (the
  capture can't see exclusive fullscreen).
- Gamma, brightness and contrast at the client's **defaults**, and no
  ReShade/colour filters or HDR. Decoding tolerates only ±1 per colour channel
  (see 6).
- The top-left of the game window is not covered by another addon frame. The
  strip draws at `TOOLTIP` strata, but other addons may draw at that strata too.
- Python environment set up as in the main README (`pip install -e ".[dev]"`).

## 2. Configure

Edit `configs/settings.yaml`:

```yaml
wow:
  client: wotlk                              # vanilla | tbc | wotlk
  addons_dir: "C:/WoW335/Interface/AddOns"   # that client's AddOns folder
  locale: enUS                               # client language (zone name table)

bridge:
  enabled: true
  spells: ["Heroic Strike", "Rend", "Battle Shout"]  # ≤ 8, exact spellbook names in the client's language, rotation order
  gcd_spell: "Battle Shout"     # a spell with no cooldown of its own; its cooldown = the GCD
  range_spell: "Heroic Strike"  # tbc/wotlk: in-range check; defaults to spells[0] if null
  range_action_slot: null       # vanilla only: action bar slot 1..120 holding a ranged spell
  block_px: 4                   # square size in screen px (strip = 26 × block_px wide)
  offset: [0, 0]                # strip offset from the window's top-left, px
  search: [400, 120]            # top-left area of the captured frame searched for the strip
  offline_after_frames: 5
  stale_s: 1.0
```

Notes per field:

- **spells**: names must match the spellbook exactly, rank omitted, in the
  client's language. An unknown name reports no cooldown for that slot. The
  order is the order of `PlayerState.spells`.
- **gcd_spell**: on 1.12.1 there is no other way to read the GCD. A remaining
  cooldown ≤ 1.5 s on this spell counts as the GCD. Leave it null and
  `gcd_s` is `None`.
- **range_action_slot** (vanilla): 1.12.1 has no `IsSpellInRange`. Put a
  ranged ability on an action bar slot and give that slot number (bar 1 =
  1..12, bar 2 = 13..24 and so on). The installer warns if it is missing; range
  then stays unavailable.
- **block_px / offset / search**: the strip must fall inside `search`
  (measured in captured-frame pixels after `capture.downscale`). If you move it
  with `offset`, grow `search` to cover `offset + 26 × block_px`.
- `capture.region` should be `window` (or a region starting at the game
  window's top-left). If you capture a whole monitor and the window is not at
  the monitor's top-left, the strip is outside `search`.

Every config change that the addon needs (spells, gcd/range, block size,
offset, zones) requires **re-running the installer and `/reload`** in game.
`search`, `offline_after_frames` and `stale_s` are bot-side only.

## 3. Install

```powershell
python tools/install_addon.py --client wotlk --addons-dir "C:\WoW335\Interface\AddOns"
```

Without `--client` / `--addons-dir` it uses `wow.client` / `wow.addons_dir`.
Options: `--config <settings.yaml>`, `--zones <name→id JSON>`, `--selftest`
(start with the test pattern on).

What it does:

1. Deletes any existing `AddOns/QuestCompleeterBridge` folder.
2. Copies `core/Encoder.lua`, `core/Readers.lua`, `core/Bridge.lua` and **only**
   `compat/<client>.lua`.
3. Writes `QuestCompleeterBridge.toc` with that client's Interface number and
   the load order `Config.lua, core\Encoder.lua, core\Readers.lua,
   compat\<client>.lua, core\Bridge.lua`.
4. Writes `Config.lua` (`QCB_Config = {...}`) from the `bridge` and `wow`
   settings. Don't edit it by hand: it is overwritten on every install.
5. Zone table: reads `data/questdb/<client>/zones_<locale>.json` if present.
   This file is written by the quest DB import (`add-quest-automation` 1.4),
   which does not exist yet, so for now it prints a note and zone id is
   always 0.

Several clients on one PC: run it once per client with that client's
`--client` and `--addons-dir`. Switch `wow.client` to the one you play.

## 4. Verify in game

1. Start the client. On the character screen, open **AddOns** and make sure
   `QuestCompleeterBridge` is enabled. If it shows "out of date", tick
   **Load out of date AddOns**. That means the wrong `--client` was used, so
   reinstall instead.
2. Log in. A 104 × 4 px (at default `block_px`) strip of coloured squares
   appears at the very top-left.
3. Type `/qcb`. Chat prints e.g. `QCB wotlk running, record 1234, 26 blocks`.
   Run it twice: the record number must increase. Other states:
   `error 1` (Lua error; the message was printed once in chat),
   `error 2` (client build doesn't match the installed client),
   `error 3` (no `Config.lua`: reinstall), `self-test`.
4. Type `/qcb selftest` to turn the test pattern on.
5. Start the bot in dry-run: `python main.py`. The preview HUD's bridge line
   must read `bridge: SELFTEST OK (wotlk)` (your client). If it reads `SELFTEST BAD`, colours are
   off: check gamma, filters and HDR.
6. `/qcb selftest` again to go back to live data. The HUD shows, for example:
   `bridge wotlk  hp 100%  mana 87%  tgt 45%  xy 42.1,63.0 z0  COMBAT`
7. Compare with the game UI: HP/power while taking damage or casting, target HP,
   a spell's cooldown, out-of-range vs in-range, and map coordinates (open the
   world map: `xy` is the map position × 100).

The live acceptance check (spec task 3.1): self-test exact, then a 5-minute
session where HP, power, target HP, cooldowns, range and position match the UI
on each client. Record results in the archived change's `design.md` API table.

## 5. Use it from code

The loop does this already when `bridge.enabled` is true (`src/wowbot/loop.py`):

```python
from wowbot.perception.bridge import BridgeReader, hud_text

reader = BridgeReader.from_config(cfg.bridge, cfg.wow.client)
reading = reader.read(frame_bgr, ts)   # once per captured frame
state = GameState(..., player=reading.player)
```

`BridgeReading`:

| field | meaning |
|---|---|
| `status` | `ok`, `selftest_ok`, `selftest_bad`, `missing`, `bad_checksum`, `bad_header`, `addon_error`, `wrong_client`, `stale` |
| `player` | `PlayerState` or `None`. `None` on any non-`ok` frame. Never the last good value. |
| `online` | `False` after `offline_after_frames` bad frames, immediately on `addon_error` / `wrong_client` / `stale` |
| `detail` | human-readable reason |

`PlayerState` (all `None` fields mean *unavailable*, never zero):

| field | type | vanilla | tbc | wotlk |
|---|---|---|---|---|
| `client`, `counter` | str, int (18-bit, wraps) | ✓ | ✓ | ✓ |
| `hp_pct` | 0-100 (`float` on modern, 0.4 % steps; `None` if the vitals block is damaged) | ✓ | ✓ | ✓ |
| `level`, `in_combat`, `dead`, `ghost` | always present | ✓ | ✓ | ✓ |
| `power_pct`, `power_type` | 0-100, `mana/rage/focus/energy/runic_power/lunar_power` | ✓ | ✓ | ✓ |
| `mana_pct` | 0-100; on modern also while in cat/bear form | when power is mana | same | same |
| `form` | `caster/cat/bear/travel/aquatic/flight/moonkin/treant/other` | `None` | `None` | `None` |
| `casting`, `channeling` | bool | ✓ from `SPELLCAST_*` events | ✓ | ✓ |
| `target` | `TargetState` or `None` = no target | ✓ | ✓ | ✓ |
| `in_range` | bool | only with `range_action_slot` | ✓ | ✓ |
| `gcd_s` | seconds | with `gcd_spell` | with `gcd_spell` | with `gcd_spell` |
| `spells[i].cooldown_s` | seconds | ✓ (spellbook index) | ✓ | ✓ |
| `spells[i].usable` | bool | `None` (no `IsUsableSpell`) | ✓ | ✓ |
| `map_x`, `map_y` | 0..1 zone map | ✓ | ✓ | ✓ |
| `zone_id` | quest DB zone id, 0 = unknown | 0 until the zone table exists | same | same |
| `facing` | radians 0..2π | `None` | `None` | ✓ |
| `ui_error`, `ui_error_seq` | last error name, sequence | ✓ | ✓ | ✓ |
| `free_bag_slots` | int | ✓ | ✓ | ✓ |

The `modern` column is in section 8.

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
- Check a field for `None` before using it. Code paths must work on all three
  clients (for example, estimate facing from movement when `facing is None`).
- Cooldowns and GCD are in 0.1 s steps; HP/power are whole percent on the
  old clients and 0.4 % steps on `modern`. `hp_pct` and the target's `hp_pct`
  can be `None` on `modern`.

## 6. Troubleshooting

| HUD / symptom | Cause | Fix |
|---|---|---|
| `bridge: disabled` | `bridge.enabled: false` | enable it |
| `BRIDGE OFFLINE: MISSING` | strip not in the search area | game not visible or minimised; `capture.region` doesn't start at the window's top-left; `offset` outside `search`; addon not loaded (`/qcb` unknown) |
| `BAD CHECKSUM` / `SELFTEST BAD` | colours altered | default gamma/brightness/contrast, no ReShade/HDR/night light, no overlay over the corner; avoid heavy `capture.downscale` |
| `ADDON ERROR (lua error (<client>))` | Lua error in the update | the message is printed once in chat; fix and `/reload` |
| `ADDON ERROR (wrong client (<client>))` | addon installed for another build (chat also prints `installed for … but this client is …` at login) | reinstall with the right `--client` |
| `ADDON ERROR (no config (<client>))` | `Config.lua` missing | reinstall with the installer, don't copy the source folder |
| `WRONG CLIENT` | strip is from a different client than `wow.client` | fix `wow.client` |
| `STALE` | strip visible but counter frozen > `stale_s` | game paused/hidden, loading screen, or the addon stopped updating (`/qcb`) |
| spell cooldown always 0 / `None` | name doesn't match the spellbook | exact name, client language, then reinstall and `/reload` |
| `in_range` always `None` on vanilla | no `range_action_slot` | set it, reinstall |
| `z0` | no zone table yet | expected until the quest DB import exists |
| strip not exactly 4 px squares | UI scale | the addon cancels UI scale using the `gxResolution` CVar and re-applies on `UI_SCALE_CHANGED` / `DISPLAY_SIZE_CHANGED`. The decoder also tolerates scaled strips. |

Decoding needs every channel within ±1 of the painted value. 64 levels per
channel are about 4 apart, so larger errors fail the checksum and the frame is
dropped rather than misread.

## 7. Changing the addon or the format

- `addon/README.md` is the format's single source of truth. Change it first,
  then the Lua encoder (`core/Bridge.lua`) and the Python decoder
  (`perception/bridge.py`) together. Bump the record version when the layout
  changes.
- Lua must stay in the Lua 5.0/5.1 common subset: no `#`, no `%` (use
  `QCB.imod`), no `...`/`select`, no `string.gmatch`, no `bit.*`, no
  `SetColorTexture`, no `C_*` (those two are allowed only in
  `compat/modern.lua`). Handlers must work with explicit args (5.1) and
  with the globals `event`/`arg1` (1.12). Use `QCB.Compat.OnEvent/OnUpdate`.
- Put client-specific API in `compat/<client>.lua`. Shared readers use feature
  detection (`if UnitPower then ... end`).
- Run the tests: `pytest tests/test_bridge.py tests/test_bridge_addon.py`. The
  addon tests run the real Lua under Lua 5.1 (`lupa`, in the `dev` extra)
  against a fake API per client and decode the result. They also lint every
  `.lua` file for the forbidden constructs. There is no Lua 5.0 interpreter in
  the tests, so 1.12.1-only syntax problems are caught by the lint only.
- Then: `ruff check .`, and test in the real client(s) you touched.

## 8. Modern client (12.x)

Only for the operator's own private server running a 12.x client.

Install:

```powershell
# settings.yaml: wow.client: modern, wow.interface: <the client's Interface number>
python tools/install_addon.py --client modern --addons-dir "<client>\Interface\AddOns"
```

The Interface number is the one the client reports (`/dump select(4, GetBuildInfo())`).
The addon also checks that the client's version starts with `12.`.

What differs from the old clients:

- **HP, mana, current power and target HP** come from four vitals blocks
  painted by `UnitHealthPercent` / `UnitPowerPercent` with colour curves
  (format: `addon/README.md`, Record v2). The addon never reads the numbers.
- **Druid**: `power_type` and `power_pct` follow the form (energy in cat form,
  rage in bear form, mana otherwise); `mana_pct` is read separately and should
  stay valid in forms (to be confirmed in game; if not, see the change's
  design decision 8). `form` names the current form.
- **Other fields** are read only when the client does not return them as secret
  values; a secret field is reported unavailable (`None`) instead.
- **Curve full scale**: `bridge.curve_full_scale` must match the range the
  client's percent functions return (100 or 1). `/qcb` prints the player's raw
  `UnitHealthPercent` out of combat: `100` at full health means 100.

| field | modern |
|---|---|
| `hp_pct`, `mana_pct`, `power_pct`, target `hp_pct` | ✓ vitals blocks (`None` when a block is damaged) |
| `power_type`, `form` | ✓ |
| `level`, `in_combat`, `dead`, `ghost` | ✓ (`level` 0, flags false if secret) |
| `casting`, `channeling`, `target` fields, `gcd_s`, `spells`, `in_range`, `map_x/y`, `facing` | ✓ when not secret, else `None` |
| `zone_id`, `ui_error`, `free_bag_slots` | ✓ |

Self-test on `modern` also checks the vitals: the HUD shows `SELFTEST OK`
only if the four curve blocks read 0, 20, 60 and 100 %.

Status (2026-12-18): implemented and tested offline against a fake 12.x API;
**not yet verified in the real client** (change `add-modern-client-vitals`,
tasks 4.x).
