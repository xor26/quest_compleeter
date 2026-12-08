"""Finite state machine: Idle -> Acquire -> InRange -> Cast -> GCDWait.

Every state needs a timeout/fallback in the real implementation; this scaffold
only wires the shape.
"""

from __future__ import annotations

import logging
from enum import Enum

from ..config import Settings
from .policy import Action, RotationPolicy
from .state import GameState

log = logging.getLogger(__name__)


class State(str, Enum):
    IDLE = "idle"
    ACQUIRE = "acquire"
    IN_RANGE = "in_range"
    CAST = "cast"
    GCD_WAIT = "gcd_wait"


class Brain:
    def __init__(self, cfg: Settings) -> None:
        self.cfg = cfg
        self.state = State.IDLE
        self.policy = RotationPolicy(cfg.control)

    def tick(self, gs: GameState) -> Action | None:
        # TODO(openspec): implement range/target-selection transitions + timeouts.
        hostile = [t for t in gs.targets if t.reaction == "hostile"] if gs.targets else []
        if not hostile:
            gs.gcd_ready_at = self.policy.ready_at
            self.state = State.IDLE
            return None

        gs.target = hostile[0]
        action = self.policy.next_action(gs)
        gs.gcd_ready_at = self.policy.ready_at  # reflects this tick's emission
        self.state = State.CAST if action is not None else State.GCD_WAIT
        return action
