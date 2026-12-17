"""Per-target classification: reaction from bar hue, name/level from OCR.

Runs after detection on every frame (enrichment, not detection):
``reaction`` is recomputed each frame from the bar's fill hue; ``name`` and
``level`` are read by OCR and cached per plate *position* (quantized bbox
center) - names are static per mob, so a plate pays OCR once instead of every
frame. The cache remembers a position for up to ``_CACHE_MAX_AGE`` frames
after it disappears, so a plate that jitters across a grid boundary does not
force a fresh read.

OCR runs on a single background worker thread: ``classify()`` never waits for
it (at most one read in flight, paced by ``read_gap``), so neither a slow read
nor the engine's one-time model load can stall the loop. Completed reads land
on the targets from the next pass. ``flush()`` pumps reads to completion for
offline tools and tests.

Reaction bands (OpenCV hue is 0..179, measured on frames/reference/):
    hostile   [168, 180) U [0, 16)   red      (measured hue 4.9)
    neutral   [16, 45)               olive    (measured hue 27.3)
    friendly  [45, 160)              green    (measured 56.9-68.9)
                                  OR blue (measured 121.2-142.7)
    unknown   [160, 168)             inconclusive - never a guess

A detector box covers the whole plate (name, bar, badge), and the bar has a
gold border: only the bar interior (the lower-middle part of the box) is
sampled, so the border, badge, name text, and background cannot outvote the
fill. The reaction is the *dominant* band by colored-pixel count (spec:
"dominant hue"): a red bar with orange anti-aliased edges averages into the
olive band with a plain circular mean, but its red pixels are the plurality.
A circular mean over the sampled hues breaks exact ties.

OCR cost (``ocr_mode``): ``full`` runs RapidOCR's stock det+cls+rec. Its text
detector resizes every input so the *short* side is >= 736 px, i.e. the 2x
upscaled plate crop is enlarged again ~2.3x before detection - most of a read's
~0.6-0.8 s. ``fast`` caps the detector by the *long* side instead (no extra
enlargement) and skips the 180-degree angle classifier (plate text is never
upside down): same text, ~4x cheaper on a synthetic live-scale plate. ``rec``
skips detection entirely and recognizes two fixed strips (name line above the
bar, level badge at its right end) - cheapest, but only as good as the strip
geometry below, which must be tuned against real frames. Engines run with
``ocr_threads`` onnxruntime threads so OCR leaves the cores to the game and YOLO.

OCR is optional (``pip install "wowbot[ocr]"``): without the extra the
classifier still assigns reactions and degrades name/level to ``None``.
"""

from __future__ import annotations

import logging
import queue
import re
import threading
import time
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
_MIN_FILL = 0.10  # colored pixels / sampled area - below this: unknown

# A detected box covers the *whole* plate: the name line above the bar, the bar
# itself, and the level badge at its right end. The bar has a bright gold
# border (hue ~30, i.e. the neutral band) and sits on arbitrary background.
# Counting every colored pixel in the box lets that border, the badge, the name
# text, or a colored background outvote the fill: a red bar can come out
# "neutral" and a blue bar likewise (see frames/source/frame_000981.png and
# frame_000545.png). Sample only the bar interior - the lower-middle part of
# the box - where the reaction fill actually lives.
_FILL_X0, _FILL_X1 = 0.10, 0.85  # fractions of box width (skip edges + badge)
_FILL_Y0, _FILL_Y1 = 0.55, 0.85  # fractions of box height (skip name + border)

# OCR crop around the bar: name sits above, level badge to the right.
_CROP_X0, _CROP_X1 = -0.6, 1.6  # multiples of bbox width
_CROP_Y0, _CROP_Y1 = -2.5, 1.5  # multiples of bbox height
# 2x upscale helps RapidOCR read the tiny name text. A read costs ~800 ms with
# the game running, so reads are paced far apart (see _DEFAULT_READ_GAP) - name
# text is static per mob, so one slow read every few seconds is fine.
_UPSCALE = 2
# ocr_mode="fast": detector limit by the long side, large enough to never
# shrink an upscaled plate crop (so text keeps its 2x size).
_FAST_DET_LIMIT = 2000
# ocr_mode="rec": strips relative to the bar box (x, y, w, h), in multiples of
# w / h. EXPERIMENTAL - tune with tools/review_classification.py on real frames.
# The rec model reads a strip as one line: too much empty margin around the
# text and it returns nothing (score 1e-50), so the strips hug the text.
# Name line measured on real frames: x[+0.02,+0.86] y[-0.15,+0.70] of the box.
_NAME_STRIP = (-0.1, 0.9, -0.25, 0.75)  # x0, x1, y0, y1
_BADGE_STRIP = (0.9, 1.6, -0.6, 1.4)
OCR_MODES = ("full", "fast", "rec")
_OCR_ATTEMPTS = 3  # per position - names are stable, a few reads are enough
_LEVEL_RE = re.compile(r"^\d{1,2}$")  # spec: a standalone 1-2 digit token
_NAME_RE = re.compile(r"[A-Za-z']{2,}")  # at least a readable word fragment

# Position cache (replaces per-track identity; no tracker in the loop).
_GRID = 64  # px; quantized plate-center cache key
_CACHE_MAX_AGE = 30  # frames a position may vanish before its entry drops
_CACHE_MAX_ENTRIES = 64  # hard cap so the cache cannot grow unbounded
# s between background reads: each read costs ~0.8 s of CPU with the game
# running, so pacing at 3 s keeps OCR at ~25% of one core and the loop at ~8 fps.
_DEFAULT_READ_GAP = 3.0


def reaction_from_bbox(frame: np.ndarray, bbox: tuple[int, int, int, int]) -> str:
    """Classify a nameplate's reaction from the bar-fill hue in ``bbox``.

    Only the bar interior is sampled, not the whole plate box: the gold bar
    border, level badge, name text, and background all carry saturated hues
    that would otherwise distort the measurement. Returns ``"unknown"`` when
    too little colored fill is present to decide.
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

    # Crop to the lower-middle part of the box: the fill, not the plate's
    # border/name/badge. At least one row/column survives for tiny boxes.
    rh, rw = roi.shape[:2]
    xs0, xs1 = int(_FILL_X0 * rw), max(int(_FILL_X0 * rw) + 1, int(_FILL_X1 * rw))
    ys0, ys1 = int(_FILL_Y0 * rh), max(int(_FILL_Y0 * rh) + 1, int(_FILL_Y1 * rh))
    roi = roi[ys0:ys1, xs0:xs1]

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
class _CacheEntry:
    """OCR state for one quantized plate position."""

    crop: object  # plate crop (or [name, badge] strips in rec mode), taken on first sight
    last_seen: int  # frame counter, for age-based pruning
    name: str | None = None
    level: int | None = None
    attempts: int = 0
    in_flight: bool = False  # a worker read is running for this entry
    done: bool = False  # name found (or budget spent) - stop trying


@dataclass
class Classifier:
    """Assigns ``reaction`` every frame and ``name``/``level`` in the background."""

    ocr_enabled: bool = True
    read_gap: float = _DEFAULT_READ_GAP  # seconds between background reads
    ocr_threads: int | None = 1  # onnxruntime intra-op threads; None = all cores
    ocr_mode: str = "full"  # full | fast | rec (see module docstring)

    def __post_init__(self) -> None:
        if self.ocr_mode not in OCR_MODES:
            raise ValueError(f"ocr_mode must be one of {OCR_MODES}, got {self.ocr_mode!r}")

    _frame: int = field(default=0, repr=False)
    _cache: dict[tuple[int, int], _CacheEntry] = field(default_factory=dict, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _queue: queue.Queue = field(
        default_factory=lambda: queue.Queue(maxsize=2), repr=False
    )
    _thread: threading.Thread | None = field(default=None, repr=False)
    _busy: bool = field(default=False, repr=False)  # one read in flight at most
    _next_read_at: float = field(default=0.0, repr=False)
    _engine: object | None = field(default=None, repr=False)  # worker-thread only
    _engine_failed: bool = field(default=False, repr=False)
    _closed: bool = field(default=False, repr=False)

    def warmup(self, timeout: float = 15.0) -> bool:
        """Load the OCR engine before the loop starts, so first reads are cheap.

        The one-time model load costs ~1.7 s of CPU; doing it here avoids a
        multi-second stall on the first live frames. Returns False if the
        engine did not settle within ``timeout`` (the loop still runs).
        """
        if not self.ocr_enabled:
            return True
        with self._lock:
            self._ensure_thread()
            try:
                # A None crop is a load-only job; the worker ignores it.
                self._queue.put_nowait(("__warmup__", None))
            except queue.Full:
                return True  # a real read is already in flight
        deadline = time.perf_counter() + timeout
        while time.perf_counter() < deadline:
            with self._lock:
                if self._engine is not None or self._engine_failed:
                    return True
            time.sleep(0.01)
        return False

    def classify(self, frame: np.ndarray, targets: list[Target]) -> None:
        """Enrich ``targets`` in place: reaction now, name/level when read.

        Never blocks on OCR: a read still running is skipped (the next pass
        picks up its result), and at most one read is submitted per call.
        """
        self._frame += 1
        now = time.perf_counter()
        seen: set[tuple[int, int]] = set()
        for target in targets:
            target.reaction = reaction_from_bbox(frame, target.bbox)
            if not self.ocr_enabled:
                continue
            key = self._key(target.bbox)
            seen.add(key)
            target.name, target.level = self._read_state(frame, target.bbox, key, now)
        self._prune(seen)

    def flush(self, timeout: float = 15.0) -> bool:
        """Pump every pending read to completion; True when all settled.

        Offline tools and tests use this to see names synchronously; the live
        loop never needs it.
        """
        deadline = time.perf_counter() + timeout
        while True:
            with self._lock:
                if self._engine_failed:
                    for entry in self._cache.values():
                        entry.done = True
                if not self._busy and all(e.done for e in self._cache.values()):
                    return True
                if not self._busy:
                    self._pump_locked()
            if time.perf_counter() >= deadline:
                return False
            time.sleep(0.01)

    def reset(self) -> None:
        """Drop cached reads - for offline passes over unrelated frames."""
        with self._lock:
            self._cache.clear()

    def close(self, timeout: float = 2.0) -> None:
        """Stop the OCR worker (the loop calls this on shutdown)."""
        with self._lock:
            self._closed = True
            thread = self._thread
        if thread is not None:
            try:
                self._queue.put_nowait(None)  # wake the worker
            except queue.Full:
                pass
            thread.join(timeout)

    # --- internals -------------------------------------------------------

    @staticmethod
    def _key(bbox: tuple[int, int, int, int]) -> tuple[int, int]:
        x, y, w, h = bbox
        return int((x + w / 2) // _GRID), int((y + h / 2) // _GRID)

    def _read_state(
        self,
        frame: np.ndarray,
        bbox: tuple[int, int, int, int],
        key: tuple[int, int],
        now: float,
    ) -> tuple[str | None, int | None]:
        """Return cached (name, level), submitting one read when allowed."""
        with self._lock:
            entry = self._cache.get(key)
            if entry is None:
                entry = _CacheEntry(crop=self._ocr_input(frame, bbox), last_seen=self._frame)
                self._cache[key] = entry
            else:
                entry.last_seen = self._frame
            if self._engine_failed:
                entry.done = True
            elif (
                not entry.done
                and not entry.in_flight
                and not self._busy
                and now >= self._next_read_at
            ):
                entry.attempts += 1
                entry.in_flight = True
                self._busy = True
                self._next_read_at = now + self.read_gap
                self._ensure_thread()
                try:
                    self._queue.put_nowait((key, entry.crop))
                except queue.Full:
                    entry.in_flight = False
                    self._busy = False
            return entry.name, entry.level

    def _pump_locked(self) -> None:
        """Submit the next eligible read, bypassing the pacing gap (flush)."""
        for key, entry in self._cache.items():
            if not entry.done and not entry.in_flight:
                entry.attempts += 1
                entry.in_flight = True
                self._busy = True
                self._ensure_thread()
                try:
                    self._queue.put_nowait((key, entry.crop))
                except queue.Full:
                    entry.in_flight = False
                    self._busy = False
                return

    def _prune(self, seen: set[tuple[int, int]]) -> None:
        with self._lock:
            stale = [
                k
                for k, e in self._cache.items()
                if k not in seen and self._frame - e.last_seen > _CACHE_MAX_AGE
            ]
            for key in stale:
                del self._cache[key]
            overflow = len(self._cache) - _CACHE_MAX_ENTRIES
            if overflow > 0:
                by_age = sorted(self._cache, key=lambda k: self._cache[k].last_seen)
                for key in by_age[:overflow]:
                    del self._cache[key]

    def _ensure_thread(self) -> None:
        """Start the OCR worker on first use (called with the lock held)."""
        if self._thread is None:
            self._thread = threading.Thread(
                target=self._worker, name="wowbot-ocr", daemon=True
            )
            self._thread.start()

    def _worker(self) -> None:
        while True:
            try:
                job = self._queue.get(timeout=0.25)
            except queue.Empty:
                with self._lock:
                    if self._closed:
                        return
                continue
            if job is None:
                return
            key, crop = job
            if crop is None:
                # warmup(): load the engine without touching a plate entry.
                self._run_read(None)
                continue
            name, level, fatal = self._run_read(crop)
            with self._lock:
                self._busy = False
                entry = self._cache.get(key)
                if entry is None:
                    continue  # position pruned while reading; result discarded
                entry.in_flight = False
                if fatal:
                    entry.done = True
                    self._engine_failed = True
                    log.warning("OCR unavailable - name/level stay unset")
                else:
                    if name is not None:
                        entry.name = name
                    if level is not None:
                        entry.level = level
                    if entry.name is not None or entry.attempts >= _OCR_ATTEMPTS:
                        entry.done = True
                log.debug(
                    "OCR key=%s attempt=%d name=%r level=%r",
                    key,
                    entry.attempts,
                    entry.name,
                    entry.level,
                )

    def _new_engine(self):
        from rapidocr_onnxruntime import RapidOCR

        kwargs: dict[str, object] = {}
        if self.ocr_threads:
            kwargs.update(intra_op_num_threads=self.ocr_threads, inter_op_num_threads=1)
        if self.ocr_mode == "fast":
            # det_model_path=None is required: rapidocr-onnxruntime 1.2.3 strips
            # the det_ prefix from every det_* kwarg and then reads det_dict
            # ['model_path'], so any det_* kwarg without it raises KeyError.
            # None makes it fall back to the packaged detection model.
            kwargs.update(
                det_limit_type="max",
                det_limit_side_len=_FAST_DET_LIMIT,
                det_model_path=None,
            )
        return RapidOCR(**kwargs)

    def _recognize(self, engine, crop) -> object:
        """Run the configured OCR mode; returns RapidOCR-style [box, text, score] rows."""
        import cv2  # lazy

        if self.ocr_mode == "rec":
            strips = [
                cv2.resize(s, None, fx=_UPSCALE, fy=_UPSCALE, interpolation=cv2.INTER_CUBIC)
                for s in crop
                if s.size
            ]
            if not strips:
                return []
            # rapidocr-onnxruntime 1.2.x exposes ``text_recognizer``; older
            # builds used ``text_rec`` - accept either.
            recog = getattr(engine, "text_recognizer", None) or engine.text_rec
            rows, _ = recog(strips)
            return [[None, text, score] for text, score in rows]
        up = cv2.resize(crop, None, fx=_UPSCALE, fy=_UPSCALE, interpolation=cv2.INTER_CUBIC)
        if self.ocr_mode == "fast":
            result, _ = engine(up, use_cls=False)
        else:
            result, _ = engine(up)
        return result

    def _run_read(
        self, crop: object
    ) -> tuple[str | None, int | None, bool]:
        """One OCR read; returns (name, level, fatal). Worker thread only."""
        engine = self._engine
        if engine is None:
            try:
                engine = self._new_engine()
            except ImportError:
                log.warning(
                    "OCR extra not installed (pip install 'wowbot[ocr]') - "
                    "name/level stay unset"
                )
                return None, None, True
            except Exception:
                log.warning(
                    "OCR engine failed to load - name/level stay unset",
                    exc_info=True,
                )
                return None, None, True
            self._engine = engine
        try:
            result = self._recognize(engine, crop)
            name, level = _parse(result)
            return name, level, False
        except Exception:  # a failed read costs an attempt, never the loop
            log.debug("OCR failed", exc_info=True)
            return None, None, False

    def _ocr_input(self, frame: np.ndarray, bbox: tuple[int, int, int, int]) -> object:
        """What the worker reads: one plate crop, or [name, badge] strips (rec)."""
        if self.ocr_mode == "rec":
            return [_region(frame, bbox, *_NAME_STRIP), _region(frame, bbox, *_BADGE_STRIP)]
        return self._crop(frame, bbox)

    @staticmethod
    def _crop(frame: np.ndarray, bbox: tuple[int, int, int, int]) -> np.ndarray:
        return _region(frame, bbox, _CROP_X0, _CROP_X1, _CROP_Y0, _CROP_Y1)


def _region(
    frame: np.ndarray,
    bbox: tuple[int, int, int, int],
    fx0: float,
    fx1: float,
    fy0: float,
    fy1: float,
) -> np.ndarray:
    """Copy of the frame region at bbox-relative offsets (multiples of w / h)."""
    x, y, w, h = bbox
    x0 = max(0, round(x + fx0 * w))
    y0 = max(0, round(y + fy0 * h))
    x1 = min(frame.shape[1], round(x + fx1 * w))
    y1 = min(frame.shape[0], round(y + fy1 * h))
    return frame[y0:y1, x0:x1].copy()


def _parse(result: object) -> tuple[str | None, int | None]:
    """Split RapidOCR output (list of [box, text, score]) into name and level.

    Token-level, not entry-level: rec mode reads a whole line as one string
    ("Stormscale 18"), and det+rec may glue the badge digits to the name too.
    A standalone 1-2 digit token is always the level (never a name part -
    names must contain letters), wherever it appears.
    """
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
        for token in text.split():
            if _LEVEL_RE.match(token):
                if level is None:
                    level = int(token)
                continue  # pure digits never belong in a name
            name_parts.append(token)
    name = " ".join(name_parts).strip()
    if name and not _NAME_RE.search(name):
        name = None  # pure garbage (punctuation/digits) - not a name
    if name:
        name = name[0].upper() + name[1:] if name[0].isalpha() else name
    return name or None, level
