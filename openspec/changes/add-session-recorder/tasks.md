# Tasks

- [ ] 1.1 Config: `telemetry.frame_hz`, `telemetry.max_session_mb`, `telemetry.jpeg_quality`, `telemetry.scale`.
- [ ] 1.2 `Recorder`: session folder, worker thread, bounded queue, drop counter, size cap, `decisions.jsonl` schema; unit tests with a temp dir and a fake slow writer.
- [ ] 1.3 Wire the recorder into `loop.py` (record every tick, frame on sample or action; close in `finally`).
- [ ] 1.4 `tools/replay.py --session`: re-run detector + classifier + brain, diff actions; test on a small synthetic session.
- [ ] 1.5 Live check: 5 min session, loop rate unchanged within 5 %, folder size within the cap.
- [ ] 1.6 `pytest -q`, `ruff check .`, `openspec validate add-session-recorder --strict`.
