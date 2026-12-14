# Tasks

## 1. Safety core

- [ ] 1.1 Add `pause_hotkey`, `max_actions_per_min`, `stale_capture_s` to `SafetyConfig` and `settings.yaml`; tests for validation.
- [ ] 1.2 `Safety`: runtime clock, pause state, action-rate window, stale-capture check, all with an injectable clock; unit tests.
- [ ] 1.3 `InputController`: track pressed keys; `release_all()`; called from `loop.py`'s `finally`. Test with a fake backend.

## 2. Hotkeys

- [ ] 2.1 Global hotkey listener (lazy import, Windows) for kill and pause; listener failure is logged and keeps Ctrl+C as the fallback.
- [ ] 2.2 HUD shows `PAUSED` / `LIVE` / `DRY-RUN`; `--live` prints limits and starts paused.

## 3. Verify

- [ ] 3.1 Live check with the game focused: kill and pause hotkeys work, no stuck keys after kill.
- [ ] 3.2 `pytest -q`, `ruff check .`, `openspec validate add-safety-controls --strict`.
