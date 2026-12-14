# Proposal

## Why

Before the bot sends a single real keypress (`--live`), the operator needs a way to stop it that always works, and limits that hold even if nobody is watching. Today only part of that exists: `safety.kill_hotkey: f12` is configured but not wired (the code comment says Ctrl+C is the panic stop), `safety.max_runtime_min: 30` is validated but never enforced, and a key held down when the loop dies stays held. All later changes (combat, navigation, quests) depend on this one.

## What Changes

- **Global kill hotkey**: a low-level keyboard listener for `safety.kill_hotkey` that works while the game has focus; pressing it stops input immediately and ends the loop.
- **Pause/resume hotkey**: new `safety.pause_hotkey` (default `f11`). It suppresses input without stopping capture and preview, and the HUD shows `PAUSED`.
- **Runtime cap enforced**: the loop stops after `safety.max_runtime_min`.
- **Release on exit**: every key the controller pressed is released on any exit path (normal, exception, kill).
- **Focus and anomaly stops**: input is suppressed when the game window loses focus (already partly there); the loop stops if the brain emits more than `safety.max_actions_per_min` actions or if capture delivers no new frame for `safety.stale_capture_s`.
- **Live-mode confirmation**: `--live` prints the active safety limits and requires the operator to press the pause hotkey once to arm input.

## Capabilities

### New Capabilities

- `safety`: stopping, pausing and bounding the bot.

## Impact

- **Code**: `control/safety.py`, `control/input.py` (pressed-key bookkeeping), `loop.py`, `config.py`/`settings.yaml` (new keys), `preview.py` (HUD state).
- **Dependencies**: `pynput` or `keyboard` for the global listener (Windows-only, lazy import).
- **Depends on**: nothing. **Required by**: `add-combat-loop`, `add-navigation`, `add-quest-automation`.
- **Out of scope**: remote stop, anti-AFK logic.
