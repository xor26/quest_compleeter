# Tasks

## 1. Addon

- [ ] 1.1 `addon/QuestCompleeterBridge/QuestCompleeterBridge.toc` (Interface 30300) and `Bridge.lua`: strip frame, scale compensation, encoder, `pcall` + error magic, ~30 Hz throttle.
- [ ] 1.2 Record v1 fields (see proposal); document the byte layout in `addon/README.md` as the single source of truth.
- [ ] 1.3 `tools/install_addon.py`: copy the addon, write `config.lua` from `bridge.spells`, optional `--selftest` pattern mode.

## 2. Decoder

- [ ] 2.1 `perception/bridge.py`: locate, sample, quantise, checksum, decode to `PlayerState`; liveness tracking.
- [ ] 2.2 Tests: synthetic strips rendered with numpy (valid, wrong checksum, shifted position, gamma-shifted colours ±2, missing).
- [ ] 2.3 `GameState.player`; wire into `loop.py`; HUD line (HP, power, target HP, x/y, bridge status).

## 3. Verify

- [ ] 3.1 Live: self-test pattern decodes exactly; then real values match the in-game UI for HP, target HP, position over a 5 min session.
- [ ] 3.2 Decode cost < 1 ms per frame (benchmark).
- [ ] 3.3 `pytest -q`, `ruff check .`, `openspec validate add-addon-state-bridge --strict`.
