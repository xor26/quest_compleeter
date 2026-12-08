# Tasks

## 1. Record shipped behavior (spec-only)

- [x] 1.1 Walk the shipped-behavior requirements in the `perception` (detector selection, YOLO detection), `preview`, and `model-validation` deltas against the code and the existing test suite; correct any wording that does not match reality (the deltas are new, so this is verification, not code).
- [x] 1.2 Verify the `data-collection` MODIFIED delta against `tools/collect_data.py` and `tests/test_collect.py` (output `<out>/source/`, manifest at the parent of the output root, record keys `file/ts/session/width/height`, no `scenario`).
- [x] 1.3 Run `openspec change validate add-classification-and-gcd-gating` and confirm exit 0.

## 2. Rotation: GCD gating

- [x] 2.1 Add the GCD gate to `RotationPolicy`: injectable clock, `_ready_at = now + gcd_ms + U(0, 0.1·gcd_ms)` on emission, `None` while gated, key index advances only on emission; new `tests/test_rotation.py` with a fake clock (gated frames emit nothing; after the window the next key in `keybinds.rotation` comes out; cycling order; empty rotation -> no action).
- [x] 2.2 Wire `Brain.tick` states: no hostile -> `IDLE`; hostile but gated -> `GCD_WAIT` + no action; hostile + ready -> `CAST` + action; copy `policy.ready_at` into `gs.gcd_ready_at`; tests for all three branches (friendly-only frames stay idle).
- [ ] 2.3 Verify in the live preview that at most one key line appears per `gcd_ms` (≈1.5 s) and the HUD alternates `cast`/`gcd_wait` while a hostile target is on screen.

## 3. Classification: name, level, reaction

- [x] 3.1 Extend `Target` with `name: str | None = None` and `level: int | None = None`; the reaction comment documents `unknown` as the classifier's inconclusive value.
- [x] 3.2 Implement `src/wowbot/perception/classify.py` reaction path (inset box, S/V gates, circular-mean hue, bands from `frames/reference/`, min-fill -> `unknown`); unit tests on synthetic bars (red/olive/green/blue/gray -> correct reaction, thin/empty fill -> `unknown`, hue wrap 0/179 handled) plus the acceptance test cropping the four known boxes from `frames/reference/*.png` -> `hostile/friendly/friendly/neutral` (skipped when the files are absent). *Note: the dominant reaction is chosen by band plurality (spec says "dominant hue"); a plain circular mean dragged the foe bar (red core + orange AA edges) into the neutral band and fails the acceptance test - circular mean is kept as the exact-tie tiebreak.*
- [x] 3.3 Implement the name/level read: one crop over `x ∈ [x−0.6w, x+1.6w]`, `y ∈ [y−2.5h, y+1.5h]`, 2× upscale, lazy RapidOCR behind the new `ocr` extra (install it in the venv), level-token/name parse, <= 3 attempts per track; tests with cv2-rendered text (readable -> parsed fields; unreadable -> unset after the attempt budget; OCR import failing -> unset, no crash).
- [x] 3.4 Wire the classifier into the loop after tracking and before decide/preview; add `ocr = [...]` to `pyproject.toml`; confirm the no-extra degrade path is covered by tests so the suite passes without it installed.
- [x] 3.5 Change the preview box label to `Name Lv<level> foe|friend|neutral` (drop confidence and track id; omit unset fields); update `tests/test_preview.py` for the label format.
- [x] 3.6 Create `tools/review_classification.py` (HTML overlay reusing the production detect -> classify -> draw path over sampled `frames/source` frames, plus a pass over `frames/reference/`); run it and inspect the output, confirming the four references label as the operator intended. *Ran it: foe/friend/friend2/neutral label as `foe/friend/friend/neutral` (red/green/green/yellow boxes); source frames show a plausible foe/neutral/friend mix plus one honest `unknown`. The tool intentionally runs without a tracker - sampled corpus frames are unrelated, and a shared identity would leak one frame's cached name onto another's plate (the `id()`-keyed cache path is now gone for untracked targets anyway).*
- [ ] 3.7 Live calibration with the operator: run the preview against the game and confirm names/levels are legible and reactions match expectation; adjust crop geometry or hue bands (against `frames/reference/`) if not.

## 4. Integration checks

- [x] 4.1 `python -m pytest -q` and `python -m ruff check .` both exit 0. *57 passed; ruff clean (added `organize_frames.py` — a personal root script, user-owned, untouched — to the existing `extend-exclude` list rather than editing it).*
- [x] 4.2 Preview smoke run (~10 s): window opens titled `QuestCompleeter`, labels render, no errors on stderr. *Ran the real loop with a driver that posts WM_CLOSE after 10 s: window found (hwnd), `running: detector=yolo dry_run=True backend=mss preview=True`, `fps=16.8 detect=34.5ms`, exit 0, no warnings. Label rendering itself is proven on real frames by the review cards (same `draw_overlay`/`label_for` path); live label confirmation happens with the operator in 2.3/3.7.*
- [x] 4.3 `openspec change validate add-classification-and-gcd-gating` exits 0 after implementation. *`openspec change validate` -> "is valid", exit 0.*

## Workflow follow-up

- Archive the change once implementation is verified and reviewed (`openspec archive add-classification-and-gcd-gating`), which lands `perception`, `preview`, `model-validation`, `rotation`, and the corrected `data-collection` into `openspec/specs/`.
