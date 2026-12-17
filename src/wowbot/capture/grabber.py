"""Screen capture with a background thread and a single latest-frame slot.

Only the newest frame matters: if perception is slower than capture, older
frames are discarded rather than queued, which keeps input latency bounded.

Capture is paced by ``capture.target_fps``. Grabbing far faster than the loop
consumes is pure waste - a 3440x1440 BGRA grab is ~20 MB of copying - so the
default sits at about twice the loop's target rate.

``capture.region`` may be ``"window"``: the client area of ``window.title`` is
resolved at start and re-checked every few seconds, so only the game is
captured (no taskbar, no neighbouring monitor) even if the window moves.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Callable
from typing import Protocol

import numpy as np

from ..config import CaptureConfig

log = logging.getLogger(__name__)

Frame = tuple[np.ndarray, float]  # (BGR/BGRA image, perf_counter timestamp)
Region = tuple[int, int, int, int]  # left, top, width, height (virtual-screen px)
RegionResolver = Callable[[], "Region | None"]

REGION_RECHECK_S = 2.0

# "Device[0] Output[1]: Res:(1920, 1080) Rot:0 Primary:False"
_OUTPUT_RE = re.compile(
    r"Device\[(\d+)\]\s+Output\[(\d+)\]:\s+Res:\((\d+),\s*(\d+)\).*?Primary:(True|False)"
)


def dxgi_output_index(
    output_info: str, rect: tuple[int, int, int, int], device_idx: int = 0
) -> int:
    """Pick the DXGI output showing the mss monitor at ``rect`` (l, t, w, h).

    mss numbers displays in ``EnumDisplayMonitors`` order and bettercam numbers
    them per adapter in DXGI's own order, so ``monitor - 1`` can select the
    wrong screen - it did: with a 3440x1440 primary and a 1920x1080 secondary
    it captured the secondary. Match on geometry instead: resolution first,
    then the primary flag (the primary display always sits at virtual (0, 0)),
    then output order as a last resort.
    """
    left, top, width, height = rect
    outputs = [
        (int(out), (int(w), int(h)), primary == "True")
        for dev, out, w, h, primary in _OUTPUT_RE.findall(output_info)
        if int(dev) == device_idx
    ]
    matches = [o for o in outputs if o[1] == (width, height)]
    if not matches:
        raise RuntimeError(
            f"bettercam: no output is {width}x{height} on device {device_idx}: "
            f"{output_info!r}"
        )
    if len(matches) == 1:
        return matches[0][0]
    wants_primary = (left, top) == (0, 0)
    flagged = [o for o in matches if o[2] is wants_primary]
    if len(flagged) == 1:
        return flagged[0][0]
    log.warning(
        "bettercam: %d outputs are %dx%d; taking output %d",
        len(matches),
        width,
        height,
        matches[0][0],
    )
    return matches[0][0]


class FrameGrabber(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def latest(self) -> Frame | None: ...


class _ThreadedGrabber:
    """Shared thread, pacing, region tracking and latest-frame slot.

    Subclasses implement ``_open()`` (return a context manager / closeable
    handle or None) and ``_grab(handle, region)`` returning a frame or None
    when nothing new is available.
    """

    def __init__(
        self,
        cfg: CaptureConfig,
        window_title: str | None = None,
        region_resolver: RegionResolver | None = None,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self.cfg = cfg
        self._clock = clock
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._latest: Frame | None = None
        self._thread: threading.Thread | None = None
        if region_resolver is None and cfg.region == "window":
            region_resolver = _window_resolver(window_title)
        self._resolver = region_resolver
        self._region: Region | None = None
        self._region_checked = float("-inf")
        self.grabs = 0  # frames produced, for tests and diagnostics

    # --- region ----------------------------------------------------------

    def current_region(self) -> Region | None:
        """Fixed region, the window's client rect (re-checked), or None = monitor."""
        if self._resolver is None:
            region = self.cfg.region
            return None if region is None or region == "window" else tuple(region)
        now = self._clock()
        if now - self._region_checked >= REGION_RECHECK_S:
            self._region_checked = now
            region = self._resolver()
            if region != self._region:
                log.info("capture region: %s", region or "window not found - full monitor")
            self._region = region
        return self._region

    # --- thread ----------------------------------------------------------

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="capture", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        interval = 1.0 / max(1, self.cfg.target_fps)
        handle = self._open()
        try:
            while not self._stop.is_set():
                t0 = time.perf_counter()
                frame = self._grab(handle, self.current_region())
                if frame is not None:
                    if self.cfg.downscale != 1.0:
                        import cv2

                        frame = cv2.resize(
                            frame, None, fx=self.cfg.downscale, fy=self.cfg.downscale
                        )
                    with self._lock:
                        self._latest = (frame, time.perf_counter())
                    self.grabs += 1
                elapsed = time.perf_counter() - t0
                if elapsed < interval:
                    self._stop.wait(interval - elapsed)
        except Exception:  # a dead capture thread must say why
            log.exception("capture thread stopped")
        finally:
            self._close(handle)

    def _open(self):
        return None

    def _close(self, handle) -> None:
        pass

    def _grab(self, handle, region: Region | None) -> np.ndarray | None:
        raise NotImplementedError

    def latest(self) -> Frame | None:
        with self._lock:
            return self._latest

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None


class MssGrabber(_ThreadedGrabber):
    """GDI/BitBlt capture. Works windowed; may return black in exclusive fullscreen."""

    def _open(self):
        import mss  # lazy: keep import errors at start(), not at module import

        sct = mss.mss()
        self._monitor = sct.monitors[self.cfg.monitor]
        return sct

    def _close(self, handle) -> None:
        if handle is not None:
            handle.close()

    def _grab(self, handle, region: Region | None) -> np.ndarray | None:
        if region is None:
            box = self._monitor
        else:
            left, top, width, height = region
            box = {"left": left, "top": top, "width": width, "height": height}
        return np.asarray(handle.grab(box))  # BGRA


class BettercamGrabber(_ThreadedGrabber):
    """DXGI desktop duplication via ``bettercam`` (``pip install -e ".[capture-dx]"``).

    The copy happens on the GPU and only changed frames are delivered, so the
    CPU cost is far below a full-monitor BitBlt. Works in windowed and
    borderless modes. ``capture.monitor`` keeps its mss meaning (1 = first
    monitor); bettercam outputs are 0-based, and regions are converted from
    virtual-screen to monitor-relative coordinates.
    """

    def _open(self):
        import bettercam  # lazy: optional extra
        import mss

        with mss.mss() as sct:
            mon = sct.monitors[self.cfg.monitor]
        self._origin = (mon["left"], mon["top"])
        self._size = (mon["width"], mon["height"])
        rect = (mon["left"], mon["top"], mon["width"], mon["height"])
        output_idx = dxgi_output_index(bettercam.output_info(), rect)
        camera = bettercam.create(output_idx=output_idx, output_color="BGRA")
        if camera is None:
            raise RuntimeError(f"bettercam: no DXGI output {output_idx}")
        self._last: np.ndarray | None = None
        return camera

    def _close(self, handle) -> None:
        if handle is not None:
            try:
                handle.release()
            except Exception:  # noqa: BLE001, S110 - best-effort teardown
                pass

    def monitor_region(self, region: Region | None) -> tuple[int, int, int, int] | None:
        """Virtual-screen (l, t, w, h) -> bettercam's monitor-relative (l, t, r, b)."""
        if region is None:
            return None
        ox, oy = self._origin
        mw, mh = self._size
        left, top, width, height = region
        l0, t0 = max(0, left - ox), max(0, top - oy)
        r0, b0 = min(mw, left - ox + width), min(mh, top - oy + height)
        if r0 <= l0 or b0 <= t0:
            return None  # window is on another monitor: capture the whole output
        return l0, t0, r0, b0

    def _grab(self, handle, region: Region | None) -> np.ndarray | None:
        frame = handle.grab(region=self.monitor_region(region))
        if frame is None:
            # No new desktop frame (static screen): DXGI returns nothing.
            # Re-publish nothing; the loop already skips unchanged timestamps.
            return None
        return frame


def _window_resolver(title: str | None) -> RegionResolver:
    from .calibration import window_region

    if not title:
        raise ValueError('capture.region "window" needs window.title')
    return lambda: window_region(title)


def make_grabber(cfg: CaptureConfig, window_title: str | None = None) -> FrameGrabber:
    if cfg.backend == "mss":
        return MssGrabber(cfg, window_title=window_title)
    if cfg.backend == "bettercam":
        return BettercamGrabber(cfg, window_title=window_title)
    raise ValueError(f"unknown capture backend: {cfg.backend!r}")
