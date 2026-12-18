# Tasks

## 1. Scope and format docs (first)

- [x] 1.1 Update `AGENTS.md` scope, `README.md` and `docs/bridge.md`: add the `modern` (12.x) client for the operator's own private server; Blizzard's official servers stay out of scope. *Also replaced the stale README scope line that named WoW Forever as the target game.*
- [x] 1.2 `addon/README.md`: record v2 (payload 62 sextets, shapeshift form, reserved HP/power sextets), the vitals blocks (encoding, slot markers, black = unavailable), client number 4, and the `modern` self-test. The README is written before the Lua and Python changes. *Plus `bridge.curve_full_scale` and the self-test inputs (0/20/60/100 %, chosen so every R value is exact).*

## 2. Addon

- [x] 2.1 `core/Bridge.lua`: `QCB.PaintBlock` and `QCB.ScreenHeight` hooks (current behaviour as default); paint record v2 when the compat layer asks for it, plus the vitals blocks. *`QCB.RECORD_BLOCKS` / `QCB.BLOCKS` (27 + 4 on modern), `QCB.PaintVitals` called after the record, `QCB.StatusNote` appended to `/qcb`.*
- [x] 2.2 `core/Encoder.lua`: record v2 (form sextet, 2 reserved, payload length 62). *No Encoder change was needed: the compat file sets `RECORD_VERSION` / `PAYLOAD_LEN` before `Bridge.lua` loads; the form and reserved sextets are written in `BuildState`.*
- [x] 2.3 `compat/modern.lua`: `QCB.Plain` for secret checks on every reader; `SetColorTexture` / `GetPhysicalScreenSize` hooks; the four color curves; slot painting per design decision 3; `GetShapeshiftFormID` form; self-test with `curve:Evaluate` at 0, 25, 50 and 100 %. *Each vitals slot is painted inside its own `pcall`; a failing slot (e.g. mana not returned) paints black and its error is shown by `/qcb`. Deviation: player level and flags have no availability bit, so a secret one reads as 0 / false instead of unavailable; any secret target field makes the whole target block unavailable. Also handles the 12.x `UI_ERROR_MESSAGE (errorType, message)` order and defines `getglobal` if missing.*
- [x] 2.4 `tools/install_addon.py`: `--client modern`, Interface from `wow.interface` (required for `modern`), `GetBuildInfo` prefix `12.`. Tests on a temp dir. *`--interface` overrides `wow.interface`; `curve_full_scale` goes into `Config.lua` for modern only.*
- [x] 2.5 Lint in `tests/test_bridge_addon.py`: allow `SetColorTexture` only in `compat/modern.lua`. Add a fake 12.x API under `lupa` with secret values modelled as opaque objects that raise on arithmetic, comparison and boolean tests; run the addon against it, in and out of combat, in caster, cat and bear forms. *Fake secrets are tables whose arithmetic and ordering raise, and `tonumber` keeps them secret; a test proves the old v1 readers fail on them. Boolean tests on secrets cannot be trapped in plain Lua, so that rule is covered by review and the live check.*

## 3. Decoder and bot

- [x] 3.1 `perception/bridge.py`: record v2, vitals blocks (complement and marker checks), client number 4; `PlayerState.hp_pct` becomes `float | None`, new `mana_pct` and `form`; `TargetState` HP from slot 3. *Sampling now returns raw RGB bytes (`sample_pixels` / `decode_pixels`); sextets are derived from them. `power_type` gains `lunar_power` (8).*
- [x] 3.2 Tests: synthetic v2 strips (all vitals present, no target, damaged block, colour shift ±2, ±5 rejected, each form), v1 tests unchanged and passing; decode cost still < 1 ms per frame. *The record's own blocks still tolerate only ±1 (checksum); the vitals tolerate ±2 and reject ±5. A v2 strip cut by the frame edge reads as missing. v1 tests unchanged except the bad-version test, which now uses version 3.*
- [x] 3.3 `config.py` / `settings.yaml`: `wow.client: modern`, `wow.interface`; consumers of `hp_pct` handle `None`; HUD shows HP, mana, power (with type) and form. *No bot code consumed `hp_pct` yet beyond the HUD, which prints `?` for an unset value.*

## 4. Verify

> **Superseded (2026-12-18):** the old clients were dropped and the strip moved to record version 3 in `modern-only-bridge`. This change's `game-state` spec delta was folded into that change, and the open live tasks 4.1-4.4 moved there as tasks 5.1-5.4 (run them there, against record v3). Nothing below was done live.

- [ ] 4.1 Live (operator, modern client): `/qcb selftest` decodes exactly; record the curve full-scale value (open question 1) and the client build and Interface (open question 3) in `design.md`.
- [ ] 4.2 Live: druid in caster, cat and bear form, in and out of combat, with and without a target: decoded HP, mana, energy/rage and target HP within 1 % of the game's frames over 5 minutes. Record whether mana is read in forms (open question 2) and which form ids appear (open question 4).
- [ ] 4.3 Only if 4.2 shows mana is unavailable in forms: implement the alternate-mana-bar fallback (design decision 8) with a synthetic-frame test, then repeat 4.2.
- [ ] 4.4 Live: record which other record fields are secret in combat (open question 5) and update the API notes in `docs/bridge.md`.
- [x] 4.5 `pytest -q`, `ruff check .`, `openspec validate add-modern-client-vitals --strict`. *207 passed / 5 skipped, ruff clean, strict validate passes (2026-12-18).*
