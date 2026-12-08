"""Tests for perception.classify: reaction hue bands + OCR name/level read."""

from __future__ import annotations

import sys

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


# --- name/level: OCR path ----------------------------------------------------


def _text_frame() -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Bar with rendered name above it and a level badge at the right."""
    frame, _ = _bar_frame(5, bar_w=100, frame_w=260)
    cv2.putText(frame, "Stormscale", (14, 55), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                (255, 255, 255), 2, cv2.LINE_AA)
    cv2.putText(frame, "18", (180, 55), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                (255, 255, 255), 2, cv2.LINE_AA)
    return frame, (70, 60, 100, 14)


def test_ocr_reads_rendered_name_and_level() -> None:
    frame, bbox = _text_frame()
    target = Target(bbox=bbox, track_id=1)
    Classifier().classify(frame, [target])
    assert target.name == "Stormscale"
    assert target.level == 18
    assert target.reaction == "hostile"  # classified in the same pass


def test_ocr_result_cached_per_track() -> None:
    frame, bbox = _text_frame()
    target = Target(bbox=bbox, track_id=7)
    clf = Classifier()
    clf.classify(frame, [target])
    cache = clf._tracks[7]
    assert cache.done and cache.name == "Stormscale"
    # A later frame forgets nothing: same track keeps its cached read.
    target2 = Target(bbox=bbox, track_id=7)
    clf.classify(frame, [target2])
    assert target2.name == "Stormscale"
    assert clf._tracks[7].attempts == cache.attempts  # no re-read


def test_ocr_unreadable_stops_after_attempt_budget() -> None:
    frame = np.zeros((120, 260, 3), dtype=np.uint8)  # nothing to read
    bbox = (70, 60, 100, 14)
    clf = Classifier()
    target = Target(bbox=bbox, track_id=3)
    for _ in range(5):
        clf.classify(frame, [target])
    cache = clf._tracks[3]
    assert cache.attempts == 3  # budget respected
    assert cache.done
    assert cache.name is None and cache.level is None


def test_ocr_missing_import_degrades_to_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "rapidocr_onnxruntime", None)  # ImportError
    frame, bbox = _text_frame()
    target = Target(bbox=bbox, track_id=1)
    Classifier().classify(frame, [target])  # must not raise
    assert target.name is None and target.level is None
    assert target.reaction == "hostile"  # reaction never depends on OCR


def test_ocr_disabled_skips_engine_entirely() -> None:
    frame, bbox = _text_frame()
    target = Target(bbox=bbox, track_id=1)
    clf = Classifier(ocr_enabled=False)
    clf.classify(frame, [target])
    assert target.name is None and target.level is None
    assert target.reaction == "hostile"
    assert clf._tracks == {}  # no cache without OCR


def test_classify_forgets_dropped_tracks() -> None:
    frame, bbox = _text_frame()
    clf = Classifier()
    clf.classify(frame, [Target(bbox=bbox, track_id=1)])
    assert 1 in clf._tracks
    clf.classify(frame, [])  # tracker dropped the track
    assert clf._tracks == {}
