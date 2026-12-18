"""Snapshot of what the brain knows on a given frame."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..perception.bridge import PlayerState
from ..perception.types import Target


@dataclass(slots=True)
class GameState:
    timestamp: float
    targets: list[Target] = field(default_factory=list)
    target: Target | None = None
    in_combat: bool = False
    gcd_ready_at: float = 0.0
    last_action_at: float = 0.0
    # Decoded bridge record for this frame; None = bridge disabled, offline,
    # or this frame's strip did not decode (never a previous frame's values).
    player: PlayerState | None = None
    # Width of the captured frame in px (plate positions are relative to it).
    frame_width: int | None = None

    def gcd_ready(self) -> bool:
        return self.timestamp >= self.gcd_ready_at
