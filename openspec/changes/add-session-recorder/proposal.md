# Proposal

## Why

`telemetry/recorder.py` is a stub ("the highest-leverage debugging tool in the project") and is not called by the loop. When the bot does something wrong live (misses a plate, targets a friend, stalls), there is no record to replay. `tools/replay.py` only re-runs detection over a folder of PNGs and knows nothing about decisions. Combat, navigation and quest work will need recorded sessions to reproduce bugs and to test changes offline.

## What Changes

- **Session recording**: when `telemetry.enabled`, each session writes a folder `data/telemetry/<session>/` with downscaled JPEG frames (at a configurable rate, default 2 Hz, and always on an action) and a `decisions.jsonl` line per loop tick: timestamp, targets (bbox, reaction, name, level), brain state, action, per-stage timings.
- **Background writer**: frames are encoded and written on a worker thread with a bounded queue; when the queue is full, frames are dropped and counted, and the loop is never blocked.
- **Size cap**: `telemetry.max_session_mb` (default 500) stops frame writing when reached; decisions keep being logged.
- **Replay of sessions**: `tools/replay.py --session <dir>` re-runs perception and the brain over a recorded session and prints where decisions differ from the recording.

## Capabilities

### New Capabilities

- `telemetry`: recording live sessions and replaying them offline.

## Impact

- **Code**: `telemetry/recorder.py`, `loop.py`, `config.py` (new keys), `tools/replay.py`.
- **Data**: `data/telemetry/` (already in `.gitignore` via `data/`; to be confirmed).
- **Depends on**: nothing. Useful to every later change.
- **Out of scope**: video encoding, uploading sessions anywhere.
