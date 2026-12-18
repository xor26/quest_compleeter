# Design

## Decisions

1. **Folder per session**: `data/telemetry/<YYYYmmdd-HHMMSS>/` with `session.json`, `frames/<tick>.jpg`, `decisions.jsonl`, `summary.json`. `data/` is already in `.gitignore`.
2. **The loop thread only queues.** `record()` builds the decision dict (cheap) and puts it, plus a reference to the frame when one is due, on a bounded queue. Downscaling, JPEG encoding and all file writes happen on one worker thread. Frames from the capture thread are new arrays each grab and the preview draws on a copy, so no copy is needed. When the queue is full the frame is dropped (counted) and the decision is still queued without its frame; if even that doesn't fit, the decision is dropped and counted too.
3. **Frame due**: every `1 / telemetry.frame_hz` seconds, and on every tick with an action. A dropped or capped frame leaves `frame: null` in its record, so a record never points at a missing file.
4. **Size cap** counts the JPEG bytes written; once over `telemetry.max_session_mb`, frames stop and decisions continue.
5. **Bridge state recorded decoded.** The strip is 4 px blocks; downscaling and JPEG destroy it. The record stores the decoded `PlayerState` as JSON and replay rebuilds it.
6. **Replay clock.** The brain gets an injectable clock and random source; replay sets it to each tick's recorded `clock` (the `perf_counter` read just before the brain ran).
7. **Same pads in replay.** The GCD pad is random (up to 10 % of the GCD). The loop seeds the brain's random source and the seed goes into `session.json`; replay seeds the same way, so unchanged code makes the same presses at the same ticks. Without this, pad differences would add up over a long fight.
8. **Diff with a tolerance.** Replay matches each recorded action to a replayed one with the same key within `--tolerance` seconds (default 0.3 s), in order, and lists what's left on either side, so a change that only shifts timing by a frame or two isn't reported.

## Risks

- A 3440×1440 frame at `scale` 0.5 and quality 80 is roughly 100–200 kB. At 2 Hz plus one per action that is about 0.5 MB/s, so the default 500 MB cap lasts around 15–25 minutes. The live check (1.5) confirms it.
- Sessions are never deleted automatically; the operator clears `data/telemetry/` when needed.
