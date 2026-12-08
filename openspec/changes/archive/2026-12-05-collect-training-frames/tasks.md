# Tasks

## 1. Collector tool (with its tests)

- [x] 1.1 Implement fixed combat output (`data/frames/combat/`, no CLI flag) with sequence numbers continuing from the highest existing file; verify `pytest tests/test_collect.py -k output` passes (frames land only under the combat directory, no overwrite of existing files) and a pilot run writes files only under that directory without overwriting prior files.
- [x] 1.2 Implement near-duplicate suppression (64×36 grayscale mean-abs-diff vs previous saved frame, default threshold 0.02, `--dedup-threshold 0` disables); verify `pytest tests/test_collect.py -k dedup` passes (identical frames → only first saved, changed frame → saved, threshold 0 → all saved).
- [x] 1.3 Implement the append-only `data/manifest.jsonl` record (`file`, `ts`, `session`, `scenario`, `width`, `height`, with `scenario` fixed to `"combat"` in stage 1) appended only after a verified write; verify `pytest tests/test_collect.py -k manifest` passes (one record per saved frame, records match files on disk, interrupted run still keeps records for frames already saved).
- [x] 1.4 Implement write verification plus the final `saved/skipped/failed` summary and non-zero exit on unwritable output; verify `pytest tests/test_collect.py -k integrity` passes (bad output path → non-zero exit with the failing path named) and the summary line appears in the pilot run output.
- [x] 1.5 Update the `tools/collect_data.py` docstring usage example to show the new `--dedup-threshold` flag and verify every command in the example runs as written.

## 2. Replay compatibility

- [x] 2.1 Change `tools/replay.py` to glob frames recursively (`rglob("*.png")`); verify `python tools/replay.py --frames data/frames` counts frames both from the `combat/` subdirectory and from legacy flat files (run against the pilot data).

## 3. Corpus collection run — combat only (stage 1)

Stage 1 collects combat screenshots only (all on the current UI settings/resolution — note any settings changes between sessions in the session log). Every other scenario is deferred to a follow-up change.

| Output directory | Target saved frames | Notes |
|---|---:|---|
| `data/frames/combat/` | ≥ 150 | rotating combat, several mobs |

- [x] 3.1 Run a 2-minute pilot combat session and verify: the summary prints a sane duplicate-skipped ratio (tune `--dedup-threshold` and re-run if nearly everything or nothing is skipped), sample PNGs open correctly, and every manifest record resolves to an existing file.
- [x] 3.2 Execute combat sessions until the target is met and verify `data/manifest.jsonl` shows ≥ 150 entries with `scenario` `combat` and no failed writes (total corpus ≈ 150+ frames).

## 4. Integration checks

- [x] 4.1 Verify corpus integrity across all sessions: every manifest entry points to an existing file and every file on disk is referenced by exactly one entry (one-off script or equivalent command; report must show 0 orphans and 0 dangling records).
- [x] 4.2 Run `python -m pytest -q` and `ruff check .` and verify both exit 0.

## Workflow follow-up

- Archive the change once implementation is verified and reviewed (`openspec archive collect-training-frames`), then confirm the archived result — this also lands the `data-collection` capability into the main specs.
