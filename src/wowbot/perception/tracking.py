"""Lightweight centroid tracker.

Gives detections stable identities between frames so the FSM does not thrash
when a nameplate jitters by a pixel. Deliberately simple (nearest-centroid
matching within a distance gate); swap for IoU/Hungarian later if needed.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from .types import Target


class CentroidTracker:
    def __init__(self, max_distance: float = 80.0, max_missed: int = 5) -> None:
        self.max_distance = max_distance
        self.max_missed = max_missed
        self._next_id = 1
        self._tracks: dict[int, tuple[float, float]] = {}
        self._missed: dict[int, int] = {}

    def update(self, targets: Sequence[Target]) -> list[Target]:
        for tid in list(self._missed):
            self._missed[tid] += 1
            if self._missed[tid] > self.max_missed:
                self._tracks.pop(tid, None)
                self._missed.pop(tid, None)

        for target in targets:
            cx, cy = target.center
            best_id, best_dist = None, self.max_distance
            for tid, (tx, ty) in self._tracks.items():
                dist = math.hypot(cx - tx, cy - ty)
                if dist < best_dist:
                    best_id, best_dist = tid, dist
            if best_id is None:
                best_id = self._next_id
                self._next_id += 1
            self._tracks[best_id] = (cx, cy)
            self._missed[best_id] = 0
            target.track_id = best_id
        return list(targets)
