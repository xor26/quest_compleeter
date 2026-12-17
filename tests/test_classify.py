"""Tests for perception.classify: reaction hue bands + OCR name/level read."""

from __future__ import annotations

import sys
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from wowbot.perception.classify import Classifier, _parse, reaction_from_bbox
from wowbot.perception.types import Target

# Ground-truth bar boxes recorded from the operator-labeled screenshots.
REFERENCE_BOXES: dict[str, list[tuple[int, int, int, int]]] = {
    "foe": [(449, 37, 92, 21)],
    "friend": [(560, 178, 69, 14), (616, 160, 74, 14), (814, 233, 76, 15)],
    "friend2": [(569, 205, 69, 14), (537, 226, 68, 14), (562, 138, 58, 14)],
    "neutral": [(780, 191, 70, 16)],
}
REFERENCE_EXPECTED = {"foe": "hostile", "friend": "friendly",
                     "friend2": "friendly", "neutral": "neutral"}


def _bar_frame(
    hue: int,
    *,
    sat: int = 255,
    val: int = 255,
    bar_w: int = 60,
    bar_h: int = 14,
    frame_w: int = 200,
    frame_h: int = 120,
) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Gray frame with one solid HSV-colored bar; returns frame + its bbox."""
    bgr = cv2.cvtColor(np.uint8([[[hue, sat, val]]]), cv2.COLOR_HSV2BGR)[0, 0]
    frame = np.full((frame_h, frame_w, 3), 30, dtype=np.uint8)
    x, y = 70, 50
    frame[y : y + bar_h, x : x + bar_w] = bgr
    return frame, (x, y, bar_w, bar_h)


# --- reaction: synthetic bars ------------------------------------------------


@pytest.mark.parametrize(
    ("hue", "expected"),
    [
        (5, "hostile"),  # red
        (27, "neutral"),  # olive
        (60, "friendly"),  # green
        (130, "friendly"),  # blue is also a friend plate
        (175, "hostile"),  # red band wraps past 179
        (0, "hostile"),  # ...and through 0
    ],
)
def test_reaction_from_hue(hue: int, expected: str) -> None:
    frame, bbox = _bar_frame(hue)
    assert reaction_from_bbox(frame, bbox) == expected


def test_reaction_gray_fill_is_unknown() -> None:
    frame, bbox = _bar_frame(0, sat=0)  # grey: below the saturation gate
    assert reaction_from_bbox(frame, bbox) == "unknown"


def test_reaction_dark_fill_is_unknown() -> None:
    frame, bbox = _bar_frame(5, val=30)  # dark: below the value gate
    assert reaction_from_bbox(frame, bbox) == "unknown"


def test_reaction_thin_fill_is_unknown() -> None:
    frame, _ = _bar_frame(5, bar_h=1)  # only 1 row of the plate is colored
    # The box claims a full-height plate: 1/14 colored < the 10% min fill.
    assert reaction_from_bbox(frame, (70, 50, 60, 14)) == "unknown"


def test_reaction_empty_bbox_is_unknown() -> None:
    frame = np.full((60, 100, 3), 30, dtype=np.uint8)
    assert reaction_from_bbox(frame, (10, 10, 0, 0)) == "unknown"
    assert reaction_from_bbox(frame, (-50, -50, 10, 10)) == "unknown"


def _plate_frame(
    fill_hue: int, bg_hue: int = 20
) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Full plate: gold name line and bar border/badge, colored bar fill.

    The box a detector reports covers all of it. The gold border and text sit
    in the neutral hue band, so a plain whole-box hue count calls a red or
    blue bar "neutral" - exactly the failure on the recorded example frames.
    """
    def bgr(hue: int) -> np.ndarray:
        return cv2.cvtColor(np.uint8([[[hue, 255, 255]]]), cv2.COLOR_HSV2BGR)[0, 0]

    frame = np.full((120, 200, 3), bgr(bg_hue), dtype=np.uint8)
    x, y, w, h = 60, 50, 80, 20
    frame[y:y + 7, x:x + w] = bgr(30)  # name line
    frame[y + 7:y + 19, x:x + w] = bgr(30)  # gold bar border
    frame[y + 9:y + 17, x + 3:x + w - 8] = bgr(fill_hue)  # the fill
    frame[y + 9:y + 17, x + w - 6:x + w] = bgr(30)  # level badge
    return frame, (x, y, w, h)


@pytest.mark.parametrize("bg_hue", [20, 60])  # neutral and green backgrounds
@pytest.mark.parametrize(
    ("fill_hue", "expected"),
    [(5, "hostile"), (120, "friendly"), (60, "friendly"), (30, "neutral")],
)
def test_reaction_ignores_plate_border_name_badge_and_background(
    fill_hue: int, expected: str, bg_hue: int
) -> None:
    frame, bbox = _plate_frame(fill_hue, bg_hue)
    assert reaction_from_bbox(frame, bbox) == expected


def test_reaction_hue_wrap_circular_mean() -> None:
    # Half the bar at hue 4, half at 176: both sit in the hostile band, which
    # wraps through 0 - the reaction must still come out hostile.
    frame = np.full((120, 200, 3), 30, dtype=np.uint8)
    left = cv2.cvtColor(np.uint8([[[4, 255, 255]]]), cv2.COLOR_HSV2BGR)[0, 0]
    right = cv2.cvtColor(np.uint8([[[176, 255, 255]]]), cv2.COLOR_HSV2BGR)[0, 0]
    frame[50:64, 70:100] = left
    frame[50:64, 100:130] = right
    assert reaction_from_bbox(frame, (70, 50, 60, 14)) == "hostile"


def test_reaction_band_tie_falls_back_to_circular_mean() -> None:
    # Equal counts of olive (20) and green (50): circular mean lands at 35,
    # inside the neutral band - the documented tie-break.
    frame = np.full((120, 200, 3), 30, dtype=np.uint8)
    olive = cv2.cvtColor(np.uint8([[[20, 255, 255]]]), cv2.COLOR_HSV2BGR)[0, 0]
    green = cv2.cvtColor(np.uint8([[[50, 255, 255]]]), cv2.COLOR_HSV2BGR)[0, 0]
    frame[50:64, 70:100] = olive
    frame[50:64, 100:130] = green
    assert reaction_from_bbox(frame, (70, 50, 60, 14)) == "neutral"


# --- reaction: acceptance against the operator-labeled screenshots ------------


@pytest.mark.parametrize("ref", sorted(REFERENCE_BOXES))
def test_reference_frames_reaction(ref: str) -> None:
    from pathlib import Path

    path = Path("frames/reference") / f"{ref}.png"
    if not path.exists():
        pytest.skip(f"reference frame {path} absent")
    frame = cv2.imread(str(path))
    assert frame is not None, f"unreadable reference frame {path}"
    for bbox in REFERENCE_BOXES[ref]:
        assert reaction_from_bbox(frame, bbox) == REFERENCE_EXPECTED[ref], (
            f"{ref} box {bbox}"
        )


# --- name/level: parsing -----------------------------------------------------


def test_parse_splits_name_and_level() -> None:
    result = [[None, "18", 0.9], [None, "Stormscale Myrmidon", 0.9]]
    assert _parse(result) == ("Stormscale Myrmidon", 18)


def test_parse_level_only_or_name_only() -> None:
    assert _parse([[None, "42", 0.9]]) == (None, 42)
    assert _parse([[None, "Thrumble", 0.9]]) == ("Thrumble", None)


def test_parse_garbage_yields_unset() -> None:
    assert _parse(None) == (None, None)
    assert _parse([]) == (None, None)
    assert _parse([[None, "...", 0.1]]) == (None, None)


# --- name/level: OCR path (background worker) --------------------------------


def _text_frame() -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Plate as the detector sees it: box covers name line + bar + badge.

    Matches measured real frames: the name sits inside the box top, the bar
    fills the bottom half, and the level badge is at the bar's right end
    (slightly past the box edge, like the real one).
    """
    frame, _ = _bar_frame(5, bar_w=100, frame_w=260)
    cv2.putText(frame, "Stormscale", (72, 48), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                (255, 255, 255), 2, cv2.LINE_AA)
    cv2.putText(frame, "18", (165, 63), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                (255, 255, 255), 2, cv2.LINE_AA)
    # Box = (70, 34, 100, 30): name y36..48 (fractions 0.07..0.47), bar
    # y50..64 (0.53..1.0). Reaction fill (0.55..0.85 -> y50.5..59.5, x80..155)
    # stays pure bar: the name is above it, the badge right of it.
    return frame, (70, 34, 100, 30)


def _settle(clf: Classifier, frame: np.ndarray, target: Target) -> Target:
    """classify -> flush -> classify: submit, drain, copy onto the target."""
    clf.classify(frame, [target])
    assert clf.flush(timeout=60.0), "OCR worker did not settle"
    clf.classify(frame, [target])
    return target


def test_ocr_reads_rendered_name_and_level() -> None:
    frame, bbox = _text_frame()
    target = _settle(Classifier(read_gap=0.0), frame, Target(bbox=bbox))
    assert target.name == "Stormscale"
    assert target.level == 18
    assert target.reaction == "hostile"  # classified in the same pass


def test_ocr_result_cached_per_position() -> None:
    frame, bbox = _text_frame()
    clf = Classifier(read_gap=0.0)
    _settle(clf, frame, Target(bbox=bbox))
    entry = next(iter(clf._cache.values()))
    assert entry.done and entry.attempts == 1
    # Same position, fresh object: served from cache on the spot, no re-read.
    target = Target(bbox=bbox)
    clf.classify(frame, [target])
    assert target.name == "Stormscale"
    assert entry.attempts == 1


def test_ocr_unreadable_stops_after_attempt_budget() -> None:
    frame = np.zeros((120, 260, 3), dtype=np.uint8)  # nothing to read
    target = Target(bbox=(70, 60, 100, 14))
    clf = Classifier(read_gap=0.0)
    for _ in range(5):  # well past the budget of 3
        clf.classify(frame, [target])
        assert clf.flush(timeout=60.0)
        clf.classify(frame, [target])
    entry = next(iter(clf._cache.values()))
    assert entry.attempts == 3  # budget respected
    assert entry.done
    assert target.name is None and target.level is None


def test_ocr_reads_are_serial_and_paced() -> None:
    frame, bbox = _text_frame()
    far = (200, 60, 100, 14)  # different cache cell (center x 250 vs 120)
    clf = Classifier(read_gap=60.0)  # a minute: nothing new may be submitted
    clf.classify(frame, [Target(bbox=bbox)])
    assert clf.flush(timeout=60.0)  # first read drains to done
    clf.classify(frame, [Target(bbox=far)])  # blocked by the pacing gap
    assert clf._cache[clf._key(far)].attempts == 0
    # flush() bypasses the gap (offline drain) - the read happens anyway.
    assert clf.flush(timeout=60.0)
    assert clf._cache[clf._key(far)].attempts > 0


def test_ocr_missing_import_degrades_to_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "rapidocr_onnxruntime", None)  # ImportError
    frame, bbox = _text_frame()
    clf = Classifier(read_gap=0.0)
    target = Target(bbox=bbox)
    clf.classify(frame, [target])
    assert clf.flush(timeout=60.0)  # worker marks the failure fatal
    clf.classify(frame, [target])
    assert target.name is None and target.level is None
    assert target.reaction == "hostile"  # reaction never depends on OCR
    # Later frames settle immediately without touching the dead engine.
    clf.classify(frame, [Target(bbox=bbox)])
    assert clf.flush(timeout=1.0)


def test_ocr_disabled_skips_engine_entirely() -> None:
    frame, bbox = _text_frame()
    target = Target(bbox=bbox)
    clf = Classifier(ocr_enabled=False)
    assert clf.warmup()  # nothing to warm up
    clf.classify(frame, [target])
    assert target.name is None and target.level is None
    assert target.reaction == "hostile"
    assert clf._cache == {}  # no cache without OCR
    assert clf._thread is None  # ...and no worker thread either


def test_warmup_loads_engine_before_any_plate_read(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeOCR:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        def __call__(self, image):
            return [], None

    monkeypatch.setitem(
        sys.modules, "rapidocr_onnxruntime", SimpleNamespace(RapidOCR=FakeOCR)
    )
    clf = Classifier()
    try:
        assert clf.warmup(timeout=5.0)
        assert clf._engine is not None
        assert clf._cache == {}  # no plate needed to trigger the load
    finally:
        clf.close()


def test_ocr_cache_prunes_stale_positions() -> None:
    frame, bbox = _text_frame()
    clf = Classifier(read_gap=0.0)
    clf.classify(frame, [Target(bbox=bbox)])
    assert clf._cache  # position remembered
    for _ in range(31):  # longer than the grace period, plate never returns
        clf.classify(frame, [])
    assert clf._cache == {}


# --- OCR cost knobs: threads and modes ------------------------------------


def _fake_engine(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    made: list[dict] = []

    class FakeOCR:
        def __init__(self, **kwargs):
            made.append(kwargs)
            self.calls: list[dict] = []

        def __call__(self, image, **kwargs):
            self.calls.append(kwargs)
            return [[None, "Stormscale", 0.9], [None, "18", 0.9]], None

        def text_recognizer(self, images):  # rapidocr-onnxruntime 1.2.x API
            return [("Stormscale", 0.9), ("18", 0.9)], 0.0

    monkeypatch.setitem(
        sys.modules, "rapidocr_onnxruntime", SimpleNamespace(RapidOCR=FakeOCR)
    )
    return made


def test_ocr_engine_gets_thread_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    made = _fake_engine(monkeypatch)
    Classifier(ocr_threads=2)._new_engine()
    assert made[-1] == {"intra_op_num_threads": 2, "inter_op_num_threads": 1}


def test_fast_mode_caps_detector_by_long_side(monkeypatch: pytest.MonkeyPatch) -> None:
    made = _fake_engine(monkeypatch)
    clf = Classifier(ocr_mode="fast")
    engine = clf._new_engine()
    assert made[-1]["det_limit_type"] == "max"
    frame, bbox = _text_frame()
    assert _parse(clf._recognize(engine, clf._ocr_input(frame, bbox))) == ("Stormscale", 18)
    assert engine.calls[-1] == {"use_cls": False}


def test_rec_mode_reads_name_and_badge_strips(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_engine(monkeypatch)
    clf = Classifier(ocr_mode="rec")
    frame, bbox = _text_frame()
    strips = clf._ocr_input(frame, bbox)
    assert isinstance(strips, list) and len(strips) == 2
    assert all(s.size for s in strips)
    assert _parse(clf._recognize(clf._new_engine(), strips)) == ("Stormscale", 18)


def test_rec_mode_falls_back_to_old_text_rec_api(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Older rapidocr builds exposed ``text_rec`` instead of ``text_recognizer``."""

    class OldOCR:
        def __init__(self, **kwargs):
            pass

        def text_rec(self, images):
            return [("Stormscale", 0.9), ("18", 0.9)], 0.0

    monkeypatch.setitem(
        sys.modules, "rapidocr_onnxruntime", SimpleNamespace(RapidOCR=OldOCR)
    )
    clf = Classifier(ocr_mode="rec")
    frame, bbox = _text_frame()
    out = clf._recognize(clf._new_engine(), clf._ocr_input(frame, bbox))
    assert _parse(out) == ("Stormscale", 18)


def test_rec_mode_reads_rendered_text() -> None:
    """End-to-end rec-only read against the real rapidocr engine."""
    pytest.importorskip("rapidocr_onnxruntime")
    frame, bbox = _text_frame()
    target = _settle(Classifier(read_gap=0.0, ocr_mode="rec"), frame, Target(bbox=bbox))
    assert target.name == "Stormscale"
    assert target.level == 18


def test_parse_splits_glued_level_token() -> None:
    """Rec reads a line as one string: 'Stormscale 18' + badge '18' must split."""
    glued = [[None, "Stormscale 18", 0.9], [None, "18", 0.9]]
    assert _parse(glued) == ("Stormscale", 18)
    assert _parse([[None, "Max Pappas 42", 0.9]]) == ("Max Pappas", 42)
    assert _parse([[None, "18", 0.9]]) == (None, 18)


def test_unknown_ocr_mode_rejected() -> None:
    with pytest.raises(ValueError):
        Classifier(ocr_mode="turbo")


def test_fast_mode_reads_rendered_text() -> None:
    pytest.importorskip("rapidocr_onnxruntime")
    frame, bbox = _text_frame()
    target = _settle(Classifier(read_gap=0.0, ocr_mode="fast"), frame, Target(bbox=bbox))
    assert target.name == "Stormscale"
    assert target.level == 18
