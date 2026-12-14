# Tasks

## 1. Addon

- [x] 1.1 `addon/QuestCompleeterBridge/core/`: strip frame, scale compensation, encoder, checksum, `pcall` + error magic, ~30 Hz throttle, `GetBuildInfo()` client check. Lua 5.0/5.1 common subset only (design decision 3). *`core/Encoder.lua`, `core/Readers.lua`, `core/Bridge.lua`; `/qcb` and `/qcb selftest` slash command.*
- [x] 1.2 Record v1 layout including client id and availability mask; document it in `addon/README.md` as the single source of truth. *26 blocks (104 px at 4 px); 18-bit counter, position and cooldowns.*
- [x] 1.3 `compat/wotlk.lua` (3.3.5a) implementing the `QCB.Read` functions. *The default readers already match 3.3.5a, so this file only sets the client identity.*
- [x] 1.4 `compat/tbc.lua` (2.4.3): same functions; facing unavailable.
- [x] 1.5 `compat/vanilla.lua` (1.12.1): same functions, with the spellbook-index cooldown lookup, cast tracking from events, action-slot range check and bag-slot counting; adapter for the implicit `this`/`event`/`arg1` handler globals.
- [x] 1.6 `tools/install_addon.py --client vanilla|tbc|wotlk --addons-dir <path>`: write the `.toc` (Interface 11200 / 20400 / 30300), copy core + that client's compat file, write `config.lua` from `bridge.spells` (and `bridge.range_action_slot` for vanilla), optional `--selftest` pattern mode. Tests on a temp dir for each client.
- [x] 1.7 Lint test for `core/`: reject `#`, `%`, `...`, `select`, `string.gmatch`, `SetColorTexture`; if `lua5.0`/`lua5.1` interpreters are installed, load the core files under both. *`tests/test_bridge_addon.py`: regex lint on every addon file (strings and comments stripped), and the real addon run under Lua 5.1 via `lupa` against a per-client fake API (1.12.1 fake calls handlers through `event`/`arg1`), decoded by the Python decoder. No Lua 5.0 interpreter was available, so 5.0 is covered by the lint only.*

## 2. Decoder

- [x] 2.1 `perception/bridge.py`: locate, sample, quantise, checksum, decode to `PlayerState` (with `client`, unavailable fields as `None`); liveness tracking; client-vs-config mismatch check. *`perception/bridge.py`. Pitch is refined against the checksum, so scaled strips decode.*
- [x] 2.2 Tests: synthetic strips rendered with numpy for each client id (valid, wrong checksum, shifted position, gamma-shifted colours ±1, missing, availability mask with facing cleared, wrong client). *Colour shift tolerance is ±1, not ±2: 64 levels over 0–255 are ~4 apart and painting already rounds by up to 0.5. Larger shifts fail the checksum instead of misreading.*
- [x] 2.3 Config `wow.client`, `wow.addons_dir`, `bridge.*`; `GameState.player`; wire into `loop.py`; HUD line (client, HP, power, target HP, x/y, bridge status). *`wow.*` and `bridge.*` config (bridge disabled by default), `GameState.player`, `bridge` stage timing, HUD line.*

## 3. Verify

- [ ] 3.1 Live, once per client (1.12.1, 2.4.3, 3.3.5a): self-test pattern decodes exactly; then real values match the in-game UI for HP, power, target HP, cooldowns, range and position over a 5 min session. Update the API table in `design.md` with what was confirmed or changed. *Still open when the change was archived (2026-12-15): needs the operator's Windows PC with each client. Offline coverage: end-to-end Lua 5.1 tests against a fake API per client.*
- [x] 3.2 Decode cost < 1 ms per frame (benchmark). *~0.1 ms per frame once located (`test_decode_cost_under_one_ms`, 3440×1440 frame).*
- [x] 3.3 `pytest -q`, `ruff check .`, `openspec validate add-addon-state-bridge --strict`. *171 passed / 5 skipped, ruff clean, strict validate passes.*
