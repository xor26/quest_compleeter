"""Rolling per-stage latency and FPS tracking.

Tracking stages separately (detect vs decide) tells you *where* time goes,
which loop-level FPS alone cannot.
"""

from __future__ import annotations

import logging
import time
from collections import deque

log = logging.getLogger(__name__)


def _avg(values: deque[float]) -> float:
    return sum(values) / len(values) if values else 0.0


class LatencyTracker:
    def __init__(self, window: int = 120) -> None:
        self.detect_ms: deque[float] = deque(maxlen=window)
        self.decide_ms: deque[float] = deque(maxlen=window)
        self.fps = 0.0
        self._frames = 0
        self._last = time.perf_counter()

    def record(self, detect_ms: float, decide_ms: float) -> None:
        self.detect_ms.append(detect_ms)
        self.decide_ms.append(decide_ms)
        self._frames += 1
        now = time.perf_counter()
        elapsed = now - self._last
        if elapsed >= 1.0:
            self.fps = self._frames / elapsed
            self._frames = 0
            self._last = now

    def log_summary(self) -> None:
        log.info(
            "fps=%.1f detect=%.2fms decide=%.2fms",
            self.fps,
            _avg(self.detect_ms),
            _avg(self.decide_ms),
        )
