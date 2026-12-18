"""Brain: the bear-only combat loop when ``combat.enabled``, else the old key cycle.

The old cycle (Idle -> Cast -> GCDWait while a hostile plate is visible) stays
for ``combat.enabled: false``; the combat loop lives in ``combat.py``.
"""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable
from enum import Enum

from ..config import Settings
from .combat import CombatBrain, Phase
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
    def __init__(
        self,
        cfg: Settings,
        clock: Callable[[], float] = time.perf_counter,
        rng: random.Random | None = None,
    ) -> None:
        # clock and rng (the GCD pad): injectable so tools/replay.py can re-run a
        # recorded session on its clock with the same pads.
        self.cfg = cfg
        self.state: State | Phase = State.IDLE
        rng = rng or random.Random()
        self.policy = RotationPolicy(cfg.control, clock=clock, rng=rng)
        self.combat = CombatBrain(cfg, clock=clock, rng=rng) if cfg.combat.enabled else None
        if self.combat is not None:
            self.state = self.combat.state

    def tick(self, gs: GameState) -> Action | None:
        if self.combat is not None:
            action = self.combat.tick(gs)
            self.state = self.combat.state
            gs.gcd_ready_at = self.combat.ready_at
            return action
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
