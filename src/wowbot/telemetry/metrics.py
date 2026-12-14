"""Rolling per-stage latency and FPS tracking.

Tracking stages separately (capture age, preprocess, inference, classify,
decide, preview) tells you *where* frame time goes, which loop-level FPS alone
cannot. Each stage keeps a rolling window of samples for median / p95; the loop
rate is sampled once per second and kept for the whole session so the shutdown
summary can report its median.
"""

from __future__ import annotations

import logging
import math
import time
from collections import deque
from collections.abc import Callable, Mapping, Sequence

log = logging.getLogger(__name__)

# Display order; stages not listed here are appended in first-seen order.
STAGES: tuple[str, ...] = (
    "capture_age",
    "preprocess",
    "infer",
    "postprocess",
    "classify",
    "bridge",
    "decide",
    "preview",
)

# Short names for the one-line HUD (the full table goes to the log).
_HUD_NAMES: dict[str, str] = {
    "bridge": "brg",
    "capture_age": "age",
    "preprocess": "pre",
    "infer": "infer",
    "postprocess": "post",
    "classify": "cls",
    "decide": "dec",
    "preview": "prev",
}


def percentile(values: Sequence[float], q: float) -> float:
    """Nearest-rank percentile (``q`` in 0..100); 0.0 for no samples."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(q / 100.0 * len(ordered)))
    return ordered[min(rank, len(ordered)) - 1]


class LatencyTracker:
    def __init__(
        self,
        window: int = 300,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._window = window
        self._clock = clock
        self._stages: dict[str, deque[float]] = {}
        self.fps = 0.0
        self.fps_samples: list[float] = []  # one per elapsed second, whole session
        self._frames = 0
        self._last = clock()

    @property
    def stages(self) -> list[str]:
        known = [s for s in STAGES if s in self._stages]
        return known + [s for s in self._stages if s not in STAGES]

    def record(self, stages: Mapping[str, float]) -> None:
        """Record one loop iteration: ``{stage: milliseconds}``."""
        for name, ms in stages.items():
            samples = self._stages.get(name)
            if samples is None:
                samples = self._stages[name] = deque(maxlen=self._window)
            samples.append(float(ms))
        self._frames += 1
        now = self._clock()
        elapsed = now - self._last
        if elapsed >= 1.0:
            self.fps = self._frames / elapsed
            self.fps_samples.append(self.fps)
            self._frames = 0
            self._last = now

    def p50(self, stage: str) -> float:
        return percentile(self._stages.get(stage, ()), 50)

    def p95(self, stage: str) -> float:
        return percentile(self._stages.get(stage, ()), 95)

    def last(self, stage: str) -> float:
        samples = self._stages.get(stage)
        return samples[-1] if samples else 0.0

    @property
    def median_fps(self) -> float:
        return percentile(self.fps_samples, 50)

    def hud_line(self) -> str:
        """Compact live breakdown, e.g. ``age 40 | infer 92 | cls 3 | prev 18 ms``."""
        parts = [f"{_HUD_NAMES.get(s, s)} {self.p50(s):.0f}" for s in self.stages]
        return " | ".join(parts) + " ms" if parts else ""

    def summary(self) -> str:
        lines = [
            (
                f"loop fps: median={self.median_fps:.1f} last={self.fps:.1f} "
                f"({len(self.fps_samples)} s sampled)"
            ),
            f"{'stage':<12} {'p50 ms':>8} {'p95 ms':>8}",
        ]
        for stage in self.stages:
            lines.append(f"{stage:<12} {self.p50(stage):8.1f} {self.p95(stage):8.1f}")
        return "\n".join(lines)

    def log_summary(self) -> None:
        log.info("latency summary\n%s", self.summary())
