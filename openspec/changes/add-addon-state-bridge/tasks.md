# Tasks

## 1. Addon

- [ ] 1.1 `addon/QuestCompleeterBridge/core/`: strip frame, scale compensation, encoder, checksum, `pcall` + error magic, ~30 Hz throttle, `GetBuildInfo()` client check. Lua 5.0/5.1 common subset only (design decision 3).
- [ ] 1.2 Record v1 layout including client id and availability mask; document it in `addon/README.md` as the single source of truth.
- [ ] 1.3 `compat/wotlk.lua` (3.3.5a) implementing the `QCB.Read` functions.
- [ ] 1.4 `compat/tbc.lua` (2.4.3): same functions; facing unavailable.
- [ ] 1.5 `compat/vanilla.lua` (1.12.1): same functions, with the spellbook-index cooldown lookup, cast tracking from events, action-slot range check and bag-slot counting; adapter for the implicit `this`/`event`/`arg1` handler globals.
- [ ] 1.6 `tools/install_addon.py --client vanilla|tbc|wotlk --addons-dir <path>`: write the `.toc` (Interface 11200 / 20400 / 30300), copy core + that client's compat file, write `config.lua` from `bridge.spells` (and `bridge.range_action_slot` for vanilla), optional `--selftest` pattern mode. Tests on a temp dir for each client.
- [ ] 1.7 Lint test for `core/`: reject `#`, `%`, `...`, `select`, `string.gmatch`, `SetColorTexture`; if `lua5.0`/`lua5.1` interpreters are installed, load the core files under both.

## 2. Decoder

- [ ] 2.1 `perception/bridge.py`: locate, sample, quantise, checksum, decode to `PlayerState` (with `client`, unavailable fields as `None`); liveness tracking; client-vs-config mismatch check.
- [ ] 2.2 Tests: synthetic strips rendered with numpy for each client id (valid, wrong checksum, shifted position, gamma-shifted colours ±2, missing, availability mask with facing cleared, wrong client).
- [ ] 2.3 Config `wow.client`, `wow.addons_dir`, `bridge.*`; `GameState.player`; wire into `loop.py`; HUD line (client, HP, power, target HP, x/y, bridge status).

## 3. Verify

- [ ] 3.1 Live, once per client (1.12.1, 2.4.3, 3.3.5a): self-test pattern decodes exactly; then real values match the in-game UI for HP, power, target HP, cooldowns, range and position over a 5 min session. Update the API table in `design.md` with what was confirmed or changed.
- [ ] 3.2 Decode cost < 1 ms per frame (benchmark).
- [ ] 3.3 `pytest -q`, `ruff check .`, `openspec validate add-addon-state-bridge --strict`.
