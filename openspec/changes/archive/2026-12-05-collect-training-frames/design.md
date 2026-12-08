# Design

## Context

`tools/collect_data.py` already samples frames via `MssGrabber` on an interval and dumps flat `frame_%06d.png` files, but every file is anonymous: no scenario, no timestamp, no dedup, no write checks. `tools/replay.py` consumes `data/frames/*.png` with a flat glob. Frames are BGRA (mss) and `data/` is gitignored. See proposal.md for motivation.

## Goals / Non-Goals

**Goals:**
- Turn the raw dumper into a corpus builder: deduplicated, manifest-backed, integrity-checked output.
- Stage 1 collects combat screenshots only: a single, well-characterized `combat` corpus, not whatever happened to be on screen. Non-combat scenarios are collected by a follow-up change.

**Non-Goals:**
- Labeling, label formats, train/val splitting (next change).
- Model training or detector changes.
- Changing `src/wowbot/` runtime modules.
- Collecting non-combat scenarios (follow-up change).

## Decisions

1. **Fixed `data/frames/combat/` directory + a one-line recursive glob fix in `tools/replay.py`.**
   Stage 1 writes every frame into the single `data/frames/combat/` directory — no scenario flag — which keeps the corpus separate from legacy flat frames and makes on-disk auditing trivial (`ls data/frames/combat`), but breaks replay's flat glob — so replay switches to `rglob("*.png")`, which also keeps old flat frames readable. Alternative — flat files in `data/frames/` — rejected: new frames would mix with legacy anonymous frames, and the flag-free directory layout must stay compatible with per-scenario subdirectories when they arrive.

2. **Dedup = mean absolute difference on a downscaled grayscale thumbnail.**
   Resize to ~64×36, grayscale, mean abs diff against the previous *saved* frame; default normalized threshold 0.02, `--dedup-threshold 0` disables. Rationale: no new dependencies (cv2/numpy already in use), PNG is lossless so simple diffing is reliable, and a tiny thumbnail is robust to HUD noise while still detecting nameplate appearance. Alternative — perceptual hash — rejected as overkill for lossless PNGs.

3. **Single append-only manifest at `data/manifest.jsonl` with a `session` field.**
   One file for later tooling to read; a session id (UTC start timestamp) distinguishes runs; one record appended per frame *as it is saved*, so Ctrl+C never loses provenance. Record: `{file, ts, session, scenario, width, height}` with `file` relative to the repo root and `scenario` fixed to `"combat"` in stage 1. Alternative — per-session manifest files — rejected: forces every downstream tool to glob and merge.

4. **Sequence numbers continue from the highest existing file in `data/frames/combat/`.**
   Re-running the collection appends (`…_000043.png`) instead of overwriting, satisfying the no-overwrite requirement without timestamped filenames.

5. **The output directory is fixed at `data/frames/combat/` — no `--scenario` flag in stage 1.**
   Stage 1 collects combat frames only, so a flag would be ceremony with no choice behind it; fixing the directory removes validation and error paths from the tool. The flag returns when other scenarios are added (follow-up change), together with its kebab-case validation. Alternative — ship the flag now and simply always pass `hostile-combat` — rejected: unused configuration is exactly the surface area stage 1 is meant to avoid.

6. **The collection plan lives in tasks.md, not in code.**
   The plan (which situations to capture, how many frames) is an operational plan, executed by running the tool — hardcoding session plans into the script would couple policy to mechanism.

## Risks / Trade-offs

- [Dedup threshold too aggressive → drops frames where a nameplate slowly moves] → threshold is conservative (0.02 of range) and tunable per run; skip counts are printed so an oddly high ratio is visible immediately.
- [Threshold too lax → duplicates slip through] → inspect `skipped` counts during the first pilot session and adjust before mass collection.
- [Disk usage: 1080p PNGs ≈ 2–5 MB × thousands ≈ 5–15 GB] → `data/` is gitignored; `capture.downscale` exists if space becomes a problem; corpus is regenerable.
- [BGRA on disk vs BGR after `cv2.imread`] → consistent with today's behavior; the future label-export step must normalize channels once — noted so the training change doesn't rediscover it.
- [Manifest and files diverge if a write fails after manifest append] → append the manifest record only after a verified `imwrite`; integrity requirement covers the inverse order.

## Migration Plan

None — additive tooling over an already-gitignored directory. Existing flat frames remain valid for replay after the glob change; the manifest starts recording from the first session run with the new tool.

## Open Questions

None blocking. Labeling-tool choice belongs to the labeling change and does not affect this design.
