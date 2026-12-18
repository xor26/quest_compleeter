"""Facing: the bridge's when available, else estimated from movement (design 4)."""

from __future__ import annotations

import math
from collections import deque

from .coords import TAU, heading_of


class FacingTracker:
    """Heading estimate for clients whose facing is unavailable.

    Positions seen while forward is held and no turn runs give the heading of
    the displacement once they span ``min_span_yd``; a turn is dead-reckoned
    from its hold time and clears the samples, so the next straight stretch
    corrects any drift.
    """

    def __init__(self, min_span_yd: float = 2.0) -> None:
        self.min_span_yd = min_span_yd
        self.estimate: float | None = None
        self.source: str | None = None  # "bridge", "moving", "turned"
        self._samples: deque[tuple[float, float]] = deque()

    def reset(self) -> None:
        """Forget everything (after a pause: combat turns the player)."""
        self.estimate = None
        self.source = None
        self._samples.clear()

    def observe(
        self,
        pos_yd: tuple[float, float] | None,
        bridge_facing: float | None,
        straight: bool,
    ) -> float | None:
        """Feed one frame. ``straight``: forward held and no turn running."""
        if bridge_facing is not None:
            self.estimate, self.source = bridge_facing % TAU, "bridge"
            self._samples.clear()
            return self.estimate
        if self.source == "bridge":  # the bridge stopped giving it (secret now)
            self.source = "turned"
        if pos_yd is None or not straight:
            self._samples.clear()
            return self.estimate
        self._samples.append(pos_yd)
        # Keep a window that just spans min_span_yd, so the estimate follows the
        # current heading and not one from long ago.
        last = self._samples[-1]
        while len(self._samples) > 2 and _dist(self._samples[1], last) >= self.min_span_yd:
            self._samples.popleft()
        first = self._samples[0]
        if _dist(first, last) >= self.min_span_yd:
            self.estimate = heading_of(last[0] - first[0], last[1] - first[1])
            self.source = "moving"
        return self.estimate

    def turned(self, signed_rad: float) -> None:
        """A turn hold was sent: + left, - right."""
        self._samples.clear()
        if self.estimate is not None and self.source != "bridge":
            self.estimate = (self.estimate + signed_rad) % TAU
            self.source = "turned"


def _dist(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])
