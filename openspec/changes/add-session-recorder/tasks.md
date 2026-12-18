# Tasks

- [x] 1.1 Config: `telemetry.frame_hz`, `telemetry.max_session_mb`, `telemetry.jpeg_quality`, `telemetry.scale`. *Also `max_pending_frames` (8): a full-size frame is ~15 MB in memory, so frames in the queue are limited separately from decisions.*
- [x] 1.2 `Recorder`: session folder, worker thread, bounded queue, drop counter, size cap, `decisions.jsonl` schema; unit tests with a temp dir and a fake slow writer. *Records also hold the decoded bridge reading (design 5); `session.json` holds the settings and the brain's GCD-pad seed (design 7); dropped, capped or failed frames leave `frame: null`.*
- [x] 1.3 Wire the recorder into `loop.py` (record every tick, frame on sample or action; close in `finally`). *Adds a `record` stage to the timings. `Brain` takes a clock and a seeded random source.*
- [x] 1.4 `tools/replay.py --session`: re-run detector + classifier + brain, diff actions; test on a small synthetic session. *Changed from the plan: the brain is fed the recorded targets and bridge state; detector + classifier (reactions only, no OCR) run only with `--perception`, on the saved frames scaled back up. Uses the recorded settings unless `--config`. Exit 0 = same, 2 = differences. Logic in `telemetry/replay.py`; tests in `tests/test_recorder.py` (13).*
- [ ] 1.5 Live check: 5 min session, loop rate unchanged within 5 %, folder size within the cap.
- [x] 1.6 `pytest -q`, `ruff check .`, `openspec validate add-session-recorder --strict`. *246 passed, 5 skipped; ruff clean; valid.*
