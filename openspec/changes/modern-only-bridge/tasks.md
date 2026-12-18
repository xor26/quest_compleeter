# Tasks

## 1. Format and change docs (first)

- [x] 1.1 `addon/README.md`: record version 3 (header 6, payload 54, mask bit 11 = form), flat file layout, no old clients. *Self-test record type is 2, not 62: block 2 would be `(3, 62, 0)`, close enough to magic block 1 that the strip locator measured a double-width block 1.*
- [x] 1.2 Fold the `game-state` delta of `add-modern-client-vitals` into this change and move its open live tasks here. *OpenSpec refuses a MODIFIED block that drops scenarios, so `Supported clients`, `Field availability` and `Strip decoding` are REMOVED and re-ADDED as `Supported client`, `Unavailable fields` and `Strip decoding and record version`. `add-modern-client-vitals` got `skip_specs: true`; it is not archived. The main spec's Purpose line was edited directly (deltas cannot change it).*

## 2. Addon

- [x] 2.1 Flat files `Encoder.lua`, `Readers.lua`, `Vitals.lua`, `Bridge.lua`; delete `core/` and `compat/`.
- [x] 2.2 Record v3 in `Bridge.lua`; error strip block 2 = `(code, 0, 0)`; build check for `12.`.
- [x] 2.3 Plain Lua 5.1: drop the 1.12 handler globals, `gxResolution`, `getglobal`, `SetTexture` painting; `%` instead of `imod`. *Also dropped the map-refresh timer and zone events (`SetMapToCurrentZone` was already a no-op on 12.x). Reordered secret checks so `Secret(v)` always runs before any nil test on `v`.*

## 3. Bot

- [x] 3.1 `perception/bridge.py`: decode only v3; remove `client`, `wrong_client`, v1/v2 constants; `power_pct` float. *`mana_pct` and `form` are now required fields. A non-3 version is checked before the checksum and reported as `bad_header` with a reinstall hint; pitch refinement keeps searching past it.*
- [x] 3.2 `tools/install_addon.py`: no `--client`; Interface required; flat file copy.
- [x] 3.3 `config.py`, `configs/settings.yaml`: remove `wow.client` and `bridge.range_action_slot`.
- [x] 3.4 `loop.py`, `telemetry/recorder.py`, `brain/combat.py`: no client. *`player_from_dict` drops unknown keys so sessions recorded with `client` still replay.*

## 4. Tests and docs

- [x] 4.1 `tests/test_bridge.py`: v3 strips only.
- [x] 4.2 `tests/test_bridge_addon.py`: one fake 12.x API; lint forbids direct health/power reads; drop old-client tests.
- [x] 4.3 `AGENTS.md`, `README.md`, `docs/bridge.md`, planned changes that name the old clients.
- [x] 4.4 `pytest -q`, `ruff check .`, `openspec validate modern-only-bridge --strict`. *246 passed / 5 skipped, ruff clean, `openspec validate --all --strict` passes (2026-12-18).*

## 5. Live (operator, modern client) — moved from add-modern-client-vitals

- [ ] 5.1 Reinstall the addon; `/qcb selftest` decodes exactly; record the curve full-scale value and the client build and Interface in `design.md`.
- [ ] 5.2 Druid in caster, cat and bear form, in and out of combat, with and without a target: decoded HP, mana, energy/rage and target HP within 1 % of the game's frames over 5 minutes. Record whether mana is read in forms and which form ids appear.
- [ ] 5.3 Only if 5.2 shows mana is unavailable in forms: implement the alternate-mana-bar fallback (`add-modern-client-vitals` design decision 8) with a synthetic-frame test, then repeat 5.2.
- [ ] 5.4 Record which record fields are secret in combat and update the API notes in `docs/bridge.md`.
