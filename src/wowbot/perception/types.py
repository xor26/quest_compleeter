"""Shared perception data types."""

from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass(slots=True)
class Target:
    """A detected nameplate (or other actionable object) in frame coordinates."""

    bbox: tuple[int, int, int, int]  # x, y, width, height
    confidence: float = 1.0
    # hostile | neutral | friendly | unknown — assigned per frame by
    # perception.classify (bar hue); `unknown` = inconclusive, never a guess.
    reaction: str = "unknown"
    name: str | None = None  # OCR of the plate; None = unreadable or OCR off
    level: int | None = None  # OCR of the level badge; None = same
    track_id: int | None = None
    timestamp: float = field(default_factory=time.perf_counter)

    @property
    def center(self) -> tuple[float, float]:
        x, y, w, h = self.bbox
        return x + w / 2.0, y + h / 2.0

    @property
    def area(self) -> int:
        return self.bbox[2] * self.bbox[3]
