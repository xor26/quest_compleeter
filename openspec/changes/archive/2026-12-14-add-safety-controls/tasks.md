# Tasks

## 1. Safety core

- [x] 1.1 Add `pause_hotkey`, `max_actions_per_min`, `stale_capture_s` to `SafetyConfig` and `settings.yaml`; tests for validation.
- [x] 1.2 `Safety`: runtime clock, pause state, action-rate window, stale-capture check, all with an injectable clock; unit tests. *Live starts paused; stale-capture stop is live-only (dry-run keeps the "waiting for capture" preview); listeners release keys on pause/stop from any thread.*
- [x] 1.3 `InputController`: track pressed keys; `release_all()`; called from `loop.py`'s `finally`. Test with a fake backend. *Holds are now non-blocking (keyDown + release thread), so combat/navigation can hold keys without stalling the loop; `hold(key, ms)` added.*

## 2. Hotkeys

- [x] 2.1 Global hotkey listener (lazy import, Windows) for kill and pause; listener failure is logged and keeps Ctrl+C as the fallback. *`control/hotkeys.py` (pynput). Live mode is refused (dry-run) when the listener fails or the game runs elevated while the bot does not.*
- [x] 2.2 HUD shows `PAUSED` / `LIVE` / `DRY-RUN`; `--live` prints limits and starts paused.

## 3. Verify

- [ ] 3.1 Live check with the game focused: kill and pause hotkeys work, no stuck keys after kill. *Needs the operator's Windows PC: `pip install -e .` (pulls pynput), `python main.py --live`, press F11 to arm, hold-test, F12 to kill. Also check the elevation refusal by running the game as administrator.*
- [x] 3.2 `pytest -q`, `ruff check .`, `openspec validate add-safety-controls --strict`. *124 passed / 5 skipped on Linux (hotkeys and input via fakes).*
