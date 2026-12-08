"""Per-target classification: reaction from bar hue, name/level from OCR.

Runs after detection and tracking on every frame (enrichment, not detection):
``reaction`` is recomputed each frame from the bar's fill hue; ``name`` and
``level`` are read once per track by OCR and then cached — names are stable, so
re-reading them every frame would burn latency for nothing.

Reaction bands (OpenCV hue is 0..179, measured on frames/reference/):
    hostile   [168, 180) U [0, 16)   red      (measured hue 4.9)
    neutral   [16, 45)               olive    (measured hue 27.3)
    friendly  [45, 160)              green    (measured 56.9-68.9)
                                  OR blue (measured 121.2-142.7)
    unknown   [160, 168)             inconclusive - never a guess

The reaction is the *dominant* band by colored-pixel count (spec: "dominant
hue"): a red bar with orange anti-aliased edges averages into the olive band
with a plain circular mean, but its red pixels are the plurality. A circular
mean over all colored hues breaks exact ties.

OCR is optional (``pip install "wowbot[ocr]"``): without the extra the
classifier still assigns reactions and degrades name/level to ``None``.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

import numpy as np

from .types import Target

log = logging.getLogger(__name__)

# (lo, hi) hue bands, OpenCV scale (0..179); hostile wraps through 0 and
# closes at 180 so the scale's top hue (179) is covered.
_HUE_BANDS: tuple[tuple[int, int, str], ...] = (
    (168, 180, "hostile"),
    (0, 16, "hostile"),
    (16, 45, "neutral"),
    (45, 160, "friendly"),
    (160, 168, "unknown"),
)
_MIN_SAT = 60  # below this a pixel is grey (tapped bars, effects)
_MIN_VAL = 50  # dark pixels are not bar fill
_MIN_FILL = 0.10  # colored pixels / bbox area - below this: unknown

# OCR crop around the bar: name sits above, level badge to the right.
_CROP_X0, _CROP_X1 = -0.6, 1.6  # multiples of bbox width
_CROP_Y0, _CROP_Y1 = -2.5, 1.5  # multiples of bbox height
_UPSCALE = 2  # corpus plates are ~8px tall; live capture ~2.7x larger
_OCR_ATTEMPTS = 3  # per track - names are stable, a few reads are enough
_LEVEL_RE = re.compile(r"^\d{1,2}$")  # spec: a standalone 1-2 digit token
_NAME_RE = re.compile(r"[A-Za-z']{2,}")  # at least a readable word fragment


def reaction_from_bbox(frame: np.ndarray, bbox: tuple[int, int, int, int]) -> str:
    """Classify a nameplate's reaction from the bar-fill hue in ``bbox``.

    Returns ``"unknown"`` when too little colored fill is present to decide.
    """
    import cv2  # lazy: keep this module importable without cv2

    x, y, w, h = bbox
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(frame.shape[1], x + w), min(frame.shape[0], y + h)
    if x1 <= x0 or y1 <= y0:
        return "unknown"
    roi = frame[y0:y1, x0:x1]
    if roi.size == 0:
        return "unknown"

    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[..., 0].astype(np.int32), hsv[..., 1], hsv[..., 2]
    colored = (sat >= _MIN_SAT) & (val >= _MIN_VAL)
    if colored.sum() < _MIN_FILL * hue.size:
        return "unknown"

    # Dominant hue band by colored-pixel count (the spec's "dominant hue"):
    # robust to anti-aliased edges whose hues sit between the bands.
    counts: dict[str, int] = {}
    for lo, hi, label in _HUE_BANDS:
        n = int((colored & (hue >= lo) & (hue < hi)).sum())
        counts[label] = counts.get(label, 0) + n
    top = max(counts.values())
    winners = [label for label, n in counts.items() if n == top]
    if len(winners) == 1:
        return winners[0]

    # Exact tie: fall back to the circular mean (hue 0 == hue 180 adjacent).
    angles = hue[colored] * (np.pi / 90.0)
    mean = np.arctan2(np.sin(angles).mean(), np.cos(angles).mean())
    mean_hue = (mean * 90.0 / np.pi) % 180.0
    for lo, hi, label in _HUE_BANDS:
        if lo <= mean_hue < hi:
            return label
    return "unknown"


@dataclass
class _TrackOcr:
    """OCR results cached for one track id."""

    name: str | None = None
    level: int | None = None
    attempts: int = 0
    done: bool = False  # name found (or budget spent) - stop trying


@dataclass
class Classifier:
    """Assigns ``reaction`` every frame and ``name``/``level`` once per track."""

    ocr_enabled: bool = True
    _engine: object | None = field(default=None, repr=False)
    _engine_failed: bool = field(default=False, repr=False)
    _tracks: dict[int, _TrackOcr] = field(default_factory=dict, repr=False)

    def classify(self, frame: np.ndarray, targets: list[Target]) -> None:
        """Enrich ``targets`` in place: reaction always, name/level when read."""
        seen: set[int] = set()
        for target in targets:
            target.reaction = reaction_from_bbox(frame, target.bbox)
            if not self.ocr_enabled:
                continue
            if target.track_id is None:
                # No stable identity: never cache under id() (Python reuses ids
                # after GC, which would leak one plate's name onto another).
                scratch = _TrackOcr()
                self._read(frame, target, scratch)
                target.name, target.level = scratch.name, scratch.level
                continue
            key = target.track_id
            cache = self._tracks.setdefault(key, _TrackOcr())
            seen.add(key)
            if cache.done:
                target.name, target.level = cache.name, cache.level
                continue
            self._read(frame, target, cache)
            target.name, target.level = cache.name, cache.level
        # Forget tracks the tracker dropped so the cache cannot grow unbounded.
        for key in [k for k in self._tracks if k not in seen]:
            del self._tracks[key]

    def _read(self, frame: np.ndarray, target: Target, cache: _TrackOcr) -> None:
        engine = self._get_engine()
        if engine is None:
            cache.done = True
            return
        cache.attempts += 1
        try:
            crop = self._crop(frame, target.bbox)
            result, _ = engine(crop)
        except Exception:  # OCR must never take the loop down
            log.debug("OCR failed", exc_info=True)
            cache.done = cache.attempts >= _OCR_ATTEMPTS
            return
        name, level = _parse(result)
        if name is not None:
            cache.name = name
        if level is not None:
            cache.level = level
        if cache.name is not None or cache.attempts >= _OCR_ATTEMPTS:
            cache.done = True
        log.debug(
            "OCR track=%s attempt=%d name=%r level=%r",
            target.track_id,
            cache.attempts,
            cache.name,
            cache.level,
        )

    def _get_engine(self) -> object | None:
        if self._engine is not None:
            return self._engine
        if self._engine_failed:
            return None
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError:
            self._engine_failed = True
            log.warning(
                "OCR extra not installed (pip install 'wowbot[ocr]') - "
                "name/level stay unset"
            )
            return None
        try:
            self._engine = RapidOCR()
        except Exception:
            self._engine_failed = True
            log.warning("OCR engine failed to load - name/level stay unset",
                        exc_info=True)
            return None
        return self._engine

    @staticmethod
    def _crop(frame: np.ndarray, bbox: tuple[int, int, int, int]) -> np.ndarray:
        import cv2  # lazy

        x, y, w, h = bbox
        x0 = max(0, round(x + _CROP_X0 * w))
        y0 = max(0, round(y + _CROP_Y0 * h))
        x1 = min(frame.shape[1], round(x + _CROP_X1 * w))
        y1 = min(frame.shape[0], round(y + _CROP_Y1 * h))
        crop = frame[y0:y1, x0:x1]
        if _UPSCALE > 1:
            crop = cv2.resize(
                crop, None, fx=_UPSCALE, fy=_UPSCALE, interpolation=cv2.INTER_CUBIC
            )
        return crop


def _parse(result: object) -> tuple[str | None, int | None]:
    """Split RapidOCR output (list of [box, text, score]) into name and level."""
    if not result:
        return None, None
    name_parts: list[str] = []
    level: int | None = None
    for entry in result:
        try:
            text = str(entry[1])
        except (IndexError, TypeError):
            continue
        text = text.strip()
        if not text:
            continue
        if level is None and _LEVEL_RE.match(text):
            level = int(text)
            continue
        name_parts.append(text)
    name = " ".join(name_parts).strip()
    if name and not _NAME_RE.search(name):
        name = None  # pure garbage (punctuation/digits) - not a name
    if name:
        name = name[0].upper() + name[1:] if name[0].isalpha() else name
    return name or None, level
