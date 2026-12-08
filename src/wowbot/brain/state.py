"""Snapshot of what the brain knows on a given frame."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..perception.types import Target


@dataclass(slots=True)
class GameState:
    timestamp: float
    targets: list[Target] = field(default_factory=list)
    target: Target | None = None
    in_combat: bool = False
    gcd_ready_at: float = 0.0
    last_action_at: float = 0.0

    def gcd_ready(self) -> bool:
        return self.timestamp >= self.gcd_ready_at
