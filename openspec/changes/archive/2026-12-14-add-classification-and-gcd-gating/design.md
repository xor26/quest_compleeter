# Design

## Context

The loop is `capture -> detect -> track -> decide -> act`, with a preview window rendering the newest frame. Detection is the trained single-class YOLO checkpoint (`best.pt`, mAP50 0.990 on the val split) reporting every box as `hostile`; `RotationPolicy.next_action()` has no timing gate and returns a key on every call; the preview label shows `conf #track_id`. The four screenshots in `frames/reference/` (operator-labeled: `foe`, `neutral`, `friend` = blue bars, `friend2` = green bars) pin this UI's nameplate convention: **name above the bar, level badge at the bar's right end, reaction encoded as bar-fill color** — red = foe, olive = neutral, green or blue = friend. Measured fill hues: 4.9 (foe), 27.3 (neutral), 56.9–68.9 (green friend), 121.2–142.7 (blue friend); a sweep of the corpus shows all three families present (≈62 % red / 14 % green / 20 % blue of colored bars), i.e. friend plates really do appear during combat captures. See proposal.md for motivation.

## Goals / Non-Goals

**Goals:**
- Record the shipped perception/preview/validation behavior as specs, and correct the `data-collection` drift.
- Reaction, name, and level on every detection — correct enough to tell friend from foe before any `--live`.
- One keypress per GCD instead of one per frame, with the gate visible in the HUD.
- Ground every color decision in `frames/reference/`, wired into the test suite.

**Non-Goals:**
- FSM range/target-selection/cooldown logic beyond the GCD gate (existing TODOs stay).
- Fallback to the classical detector, multi-class reaction training, corpus relabeling.
- Kill hotkey, DXGI backend, telemetry persistence.

## Decisions

1. **Classification is a separate enrichment step after detection, not part of the detector.**
   Loop order: `detect -> classify(frame, targets) -> decide -> preview`; the classifier mutates `Target` in place (reaction, name, level). The detector stays a pure localizer so both detectors and the validation tool share one classification path, and OCR cost is controlled at loop level rather than hidden inside `detect()`. Alternative — classify inside `YoloDetector`: rejected, it would duplicate logic for the classical detector and make `detect()` do unbounded OCR.
   *Amended after the live smoke (operator: "get rid of tracker"): the centroid tracker left the loop — it cost microseconds but bought nothing the classifier needed. Identity for OCR caching is now the plate's quantized position (decision 4); `perception/tracking.py` stays in the tree in case a consumer returns.*

2. **Reaction = dominant hue band of the colored fill inside the bar, banded from the reference screenshots.**
   Sample the bar interior only — the detected box covers the whole plate (name line, bar, level badge) and the bar has a gold border whose hue (~30) lies in the neutral band; counting the whole box made a red bar in `frame_000981.png` come out `neutral` (hostile 310 px vs neutral 323 px) and a blue bar in `frame_000545.png` likewise. Cropping the lower-middle part of the box (x 10–85 %, y 55–85 %) leaves the fill and excludes border/badge/name/background. Keep pixels with S >= 60 and V >= 50; bands (OpenCV 0–179): `hostile [168,180) ∪ [0,16)`, `neutral [16,45)`, `friendly [45,160)`, `unknown [160,168)`, plus a minimum colored-fill fraction (≈10 %) below which the answer is `unknown`. The winner is the band with the most colored pixels — a plain circular mean drags the foe bar (red core + orange anti-aliased edges, measured mean 18°) into the neutral band and fails the acceptance test; the circular mean only breaks exact ties. Recomputed **every frame** — not cached — because a pulled neutral mob turns red mid-fight and must be observed; `unknown` is safe (the brain simply does not act on it). Alternatives — sample the name text color: rejected (outline/antialias noise); multi-class model: rejected (relabel + retrain for an exact rule); cache reaction per position: rejected (would hide pull transitions).

3. **Name/level by OCR of one plate region, optional `ocr` extra, degrade to unset.**
   One crop per read: `x ∈ [x−0.6w, x+1.6w]`, `y ∈ [y−2.5h, y+1.5h]` — covers the name line above the bar and the level badge at the bar's right end. 2× upscale (needed for the tiny name text), OCR with **RapidOCR (onnxruntime)** — pip-only, bundled models, no external binary (pytesseract) and no first-run model download (EasyOCR); lazy import behind a new `ocr` extra. Parse: a standalone 1–2 digit token -> `level`, the remaining words -> `name`; anything else stays unset. Live capture runs at native resolution (≈2.7× the corpus's 1280×544), so live text is substantially larger than in the corpus frames. OCR is on by default (`perception.ocr: true`); its one-time engine load is paid in a pre-loop `warmup()` so it cannot stall the first live frames, and steady reads are small (~40 ms at 1 s intervals). Reads are paced 3 s apart because each costs ~0.8 s of CPU with the game running (names are static per mob, so slow reads are fine). Set `perception.ocr: false` for reaction-only targeting.

4. **OCR bounded per plate position, off the loop thread; reaction never cached.**
   The classifier keeps `quantized plate center -> (name, level, attempts, crop)` (64 px grid, 30-frame grace so a jittering plate does not force a re-read, 64-entry cap): OCR runs for a new position or until 3 failed attempts, so unreadable plates stop paying OCR while readable ones pay once. All reads happen on a single background worker — `classify()` never blocks (at most one read in flight, paced by `read_gap` ≈ 3 s so the OCR engine yields the CPU to YOLO), and the engine's one-time model load happens there too; completed reads land on the targets from the next pass. Name and level are static per mob — safe to cache; reaction is not (decision 2). Alternatives — keep the centroid tracker as the identity: rejected by the operator after the live smoke (complexity without a performance win); per-frame re-reads: rejected (the stall this change removes); thread pool: rejected (serial single reader matches the pacing budget).

5. **GCD gate lives in `RotationPolicy` with an injectable clock.**
   `_ready_at` starts at 0; on emission `_ready_at = now + gcd_ms/1000 + U(0, 0.1·gcd_ms/1000)` — a uniform never-early pad (a log-normal centered on `gcd_ms` would land half its samples before the cooldown and clip). While gated, `next_action()` returns `None` and the key index does not advance. `Brain.tick` maps the outcome: no hostile -> `IDLE`; hostile but gated -> `GCD_WAIT`; action emitted -> `CAST`, and it copies `policy.ready_at` into `gs.gcd_ready_at` for telemetry. Alternatives — gate in the loop: rejected (the loop stays mechanism-free); gate in `Brain`: rejected (the policy owns emission timing and must be testable without the FSM). Tests use a fake clock — no sleeps.

6. **Preview label is `Name Lv<level> <reaction>`; confidence and track id leave the box.**
   Reaction words are the operator's: `foe | friend | neutral` (the internal enum stays `hostile | friendly | neutral | unknown`; `unknown` displays as-is). Unset fields are omitted (`Lv18 foe`, `Stormscale Myrmidon foe`). Box colors stay semantic (hostile red / neutral yellow / friendly green / unknown gray) — they describe our verdict, not the plate's hue. The HUD is unchanged apart from the gate's effect (`key=-` and `state=gcd_wait` while gated).

7. **`frames/reference/` is the calibration standard and an acceptance fixture.**
   The four screenshots live in `frames/reference/` (excluded from corpus tooling: `collect_data` writes only `frames/source/`, `resize_frames` matches only top-level `frame_*.png`). A test crops the four known boxes straight from those files and asserts the classifier returns `hostile / friendly / friendly / neutral`; `tools/review_classification.py` re-renders them so any future band tweak visibly passes or fails against the operator's own labels.

8. **No new configuration keys.**
   `control.gcd_ms` already exists; hue bands and crop geometry are named constants at the top of `classify.py` with a comment pointing at `frames/reference/`. Promote them to `settings.yaml` only if the UI is ever reskinned — a key nobody changes is config surface the schema would carry for nothing.

## Risks / Trade-offs

- [OCR reads game text poorly] -> live resolution is larger than the corpus; the review tool plus live calibration (task 3.7); unreadable fields stay unset — the bot degrades to reaction-only targeting, never to invented names.
- [Operator reskins nameplates] -> bands live in one commented constant block; `frames/reference/` plus the acceptance test make re-calibration a visible, testable edit.
- [Almost-empty bars -> `unknown`] -> accepted: unknown means no action, the safe direction; the fill threshold is a tunable constant.
- [Per-frame reaction could flicker] -> S/V gates make the sampled color stable in practice; the alternative (caching) hides pull transitions, which is worse.
- [OCR extra missing in some environments] -> lazy import plus unset fields; the core loop and the tests never require it.
- [Correcting `data-collection` inside this change] -> spec-only, and `tests/test_collect.py` already pins the behavior the delta describes.

## Migration Plan

Additive. Existing frames, manifest, and labels are untouched; `frames/reference/` is new data consumed only by tests and the review tool. The `ocr` extra is opt-in (`pip install -e ".[ocr]"`). The `data-collection` delta replaces two stale requirements when the change is archived; no code changes accompany it.

## Open Questions

- ~~OCR package pin~~ — resolved at install time: `rapidocr` (umbrella) depends on `opencv-python-headless`, which clobbers the GUI `cv2` the preview needs, so the extra pins `rapidocr-onnxruntime` + `onnxruntime`.
- Level badge side: all four references show it at the bar's right end; confirm against the live UI in task 3.7 in case an addon relocates it.
