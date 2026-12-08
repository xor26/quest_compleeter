"""Screen capture with a background thread and a single latest-frame slot.

Only the newest frame matters: if perception is slower than capture, older
frames are discarded rather than queued, which keeps input latency bounded.
"""

from __future__ import annotations

import threading
import time
from typing import Protocol

import numpy as np

from ..config import CaptureConfig

Frame = tuple[np.ndarray, float]  # (BGR/BGRA image, perf_counter timestamp)


class FrameGrabber(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def latest(self) -> Frame | None: ...


class MssGrabber:
    """GDI/BitBlt capture. Works windowed; may return black in exclusive fullscreen."""

    def __init__(self, cfg: CaptureConfig) -> None:
        self.cfg = cfg
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._latest: Frame | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="capture", daemon=True)
        self._thread.start()

    def _region(self, monitor: dict) -> dict:
        if self.cfg.region is None:
            return monitor
        left, top, width, height = self.cfg.region
        return {"left": left, "top": top, "width": width, "height": height}

    def _run(self) -> None:
        import mss  # lazy: keep import errors at start(), not at module import

        interval = 1.0 / max(1, self.cfg.target_fps)
        with mss.mss() as sct:
            region = self._region(sct.monitors[self.cfg.monitor])
            while not self._stop.is_set():
                t0 = time.perf_counter()
                raw = sct.grab(region)
                frame = np.asarray(raw)  # BGRA
                if self.cfg.downscale != 1.0:
                    import cv2

                    frame = cv2.resize(
                        frame, None, fx=self.cfg.downscale, fy=self.cfg.downscale
                    )
                with self._lock:
                    self._latest = (frame, time.perf_counter())
                elapsed = time.perf_counter() - t0
                if elapsed < interval:
                    time.sleep(interval - elapsed)

    def latest(self) -> Frame | None:
        with self._lock:
            return self._latest

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None


class BettercamGrabber:
    """DXGI desktop-duplication capture. Preferred for games; requires ``capture-dx``."""

    def __init__(self, cfg: CaptureConfig) -> None:
        self.cfg = cfg
        raise NotImplementedError(
            "bettercam backend not implemented yet; use backend: mss for now"
        )

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def latest(self) -> Frame | None:
        return None


def make_grabber(cfg: CaptureConfig) -> FrameGrabber:
    if cfg.backend == "mss":
        return MssGrabber(cfg)
    if cfg.backend == "bettercam":
        return BettercamGrabber(cfg)
    raise ValueError(f"unknown capture backend: {cfg.backend!r}")
