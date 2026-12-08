"""Session recorder: capture (frame, state, action) tuples for offline replay.

This is the highest-leverage debugging tool in the project. Build it before the
YOLO phase so perception changes can be validated against fixed recordings.

TODO(openspec): persist frames (compressed) + a JSONL sidecar of decisions.
"""

from __future__ import annotations

from pathlib import Path

from ..config import TelemetryConfig


class Recorder:
    def __init__(self, cfg: TelemetryConfig) -> None:
        self.dir = Path(cfg.dir)
        self.enabled = cfg.enabled
        if self.enabled:
            self.dir.mkdir(parents=True, exist_ok=True)

    def record(self, frame, state, action) -> None:
        if not self.enabled:
            return
        # TODO: write frame + decision metadata.

    def close(self) -> None:
        pass
