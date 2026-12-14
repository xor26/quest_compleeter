# Proposal

## Why

YOLO detection, the live preview window, and the offline validation tool all shipped in earlier sessions but live only in code: `openspec/specs/` still describes a classical nameplate detector and a `data/frames/combat/` corpus that no longer exists. At the same time the bot cannot yet be trusted to act on what it sees — the single-class model labels every detection `hostile`, so friendly and neutral plates (the blue and green bars in `frames/reference/`) would be targeted exactly like red ones, and the rotation policy emits a key on every frame while a target is visible (one press per frame, no global cooldown). The preview answers none of the operator's real questions: it shows a track id where name, level, and reaction belong. This change records the shipped capabilities as specs, then closes both correctness gaps, using the four operator-provided screenshots in `frames/reference/` as reaction ground truth.

## What Changes

- **Record shipped behavior (spec-only)**:
  - New `perception` capability: detector selection (`nameplates` | `yolo`) and the YOLO detector's frame-in/targets-out contract.
  - New `preview` capability: annotated window (titled `QuestCompleeter`), status HUD, quit keys, waiting placeholder, non-fatal degradation, `--no-preview`.
  - New `model-validation` capability: `tools/validate_model.py` metrics plus a self-contained overlay review produced on the bot's own detector code path.
  - Correct `data-collection`: today's collector writes `<out>/source/` (default `frames/source/`) and records `{file, ts, session, width, height}` in `manifest.jsonl` at the parent of the output root — the spec's `data/frames/combat/` directory and `scenario` field are stale (spec correction only, no code change; `tests/test_collect.py` already pins the real behavior).
- **Target classification (new)**: `Target` gains `name` and `level`; reaction is derived per frame from the bar's fill hue using bands measured from `frames/reference/` — red → `hostile`, olive/yellow → `neutral`, green *or* blue → `friendly`, inconclusive → `unknown`; name and level come from one OCR pass over the plate region (name line above the bar, level badge at the bar's right end), attempted a bounded number of times per plate position and run on a background worker so the loop never waits on OCR. Wired into the loop after detection; the preview box label becomes `Name Lv12 foe|friend|neutral` (confidence and track id leave the label).
- **GCD gating (new)**: `RotationPolicy` emits at most one action per `control.gcd_ms` plus a humanized never-early pad, and advances its key index only on emission; the brain acts only on `hostile` targets and reports `idle` | `cast` | `gcd_wait`.
- **New tooling**: `tools/review_classification.py` renders an HTML review of reaction/name/level over sampled corpus frames and doubles as the acceptance check against `frames/reference/`; a new optional `ocr` extra in `pyproject.toml`.

## Capabilities

### New Capabilities

- `perception`: detecting targets and classifying what they are (reaction, name, level).
- `preview`: the live "what the bot sees" window and its HUD.
- `model-validation`: offline checkpoint evidence before live use.
- `rotation`: when and what to press (GCD gating, hostile-only engagement).

### Modified Capabilities

- `data-collection`: spec corrected to the current `frames/source/` layout and manifest record — behavior already shipped and covered by `tests/test_collect.py`.

## Impact

- **Code**: `src/wowbot/perception/types.py` (new `Target` fields), new `src/wowbot/perception/classify.py`, `src/wowbot/loop.py` (classify step), `src/wowbot/preview.py` (label format), `src/wowbot/brain/policy.py` + `brain/fsm.py` (gate and states), `pyproject.toml` (`ocr` extra), new `tools/review_classification.py`, new `tests/test_classify.py` and `tests/test_rotation.py`, updates to `tests/test_preview.py`.
- **Data**: new `frames/reference/` holding the four operator-provided reaction screenshots; corpus tooling is unaffected (`resize_frames` matches only top-level `frame_*.png`, `collect_data` only writes `frames/source/`).
- **Config**: no new keys — `control.gcd_ms` (1500) already exists; hue bands and crop geometry are named constants derived from `frames/reference/`, promoted to config only if the UI is ever reskinned.
- **Depends on**: nothing else active in `openspec/changes/` — the shipped YOLO/preview/validation work is an input, not a pending change.
- **Out of scope**: FSM range/target-selection/cooldown logic beyond the GCD gate, the F12 kill hotkey, classical-detector fallback on YOLO load failure, a multi-class reaction model, corpus relabeling/retraining, DXGI capture backend.
