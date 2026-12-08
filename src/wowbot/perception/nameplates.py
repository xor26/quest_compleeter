"""Classical nameplate detector (v0).

Planned pipeline:
  1. Convert the ROI to HSV and threshold the hostile-nameplate red band.
  2. Find contours; keep those whose aspect ratio, area, and fill ratio match a
     solid health bar (not a spell effect).
  3. Classify reaction by dominant hue (red hostile, yellow neutral, green
     friendly, grey tapped).
  4. Temporal filter: require persistence across N of the last M frames.

TODO(openspec): implement in a dedicated change; keep this file dependency-free
of game state.
"""

from __future__ import annotations

import numpy as np

from ..config import NameplateConfig
from .types import Target


class NameplateDetector:
    def __init__(self, cfg: NameplateConfig) -> None:
        self.cfg = cfg

    def detect(self, frame: np.ndarray, timestamp: float) -> list[Target]:
        # Stub: no detections yet.
        return []
