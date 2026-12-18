"""Brain: the bear-only combat loop when ``combat.enabled``, navigation when
``nav.enabled``, else the old key cycle.

The old cycle (Idle -> Cast -> GCDWait while a hostile plate is visible) stays
for ``combat.enabled: false`` and ``nav.enabled: false``; the combat loop lives
in ``combat.py``, navigation in ``nav/``.

Navigation moves the player only while the combat loop is looking for a target
(or, without the combat loop, while out of combat) and the player is alive; on
any other frame it is paused, which releases a held forward key first.
"""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable
from enum import Enum

from ..config import Settings
from ..nav.coords import MapScaleStore
from ..nav.navigator import Navigator, NavPhase
from ..nav.route import Route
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
        nav_store: MapScaleStore | None = None,
        nav_route: Route | None = None,
    ) -> None:
        # clock and rng (the GCD pad): injectable so tools/replay.py can re-run a
        # recorded session on its clock with the same pads; nav_store and
        # nav_route: the map scales and route the session was recorded with.
        self.cfg = cfg
        self.state: State | Phase | NavPhase = State.IDLE
        rng = rng or random.Random()
        self.policy = RotationPolicy(cfg.control, clock=clock, rng=rng)
        self.combat = CombatBrain(cfg, clock=clock, rng=rng) if cfg.combat.enabled else None
        self.nav = (
            Navigator(cfg, clock=clock, store=nav_store, route=nav_route) if cfg.nav.enabled else None
        )
        if self.combat is not None:
            self.state = self.combat.state

    def _nav_may_drive(self, gs: GameState) -> bool:
        p = gs.player
        if p is None or p.dead or p.ghost or p.in_combat:
            return False
        return self.combat is None or self.combat.phase is Phase.ACQUIRE

    def tick(self, gs: GameState) -> Action | None:
        if self.nav is not None:
            return self._tick_with_nav(gs, self.nav)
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

    def _tick_with_nav(self, gs: GameState, nav: Navigator) -> Action | None:
        if not self._nav_may_drive(gs):
            stop = nav.pause()
            if stop is not None:
                # Release forward before combat acts, or it runs past the mob.
                self.state = NavPhase.TRAVEL
                return stop
            if self.combat is None:
                self.state = State.IDLE
                return None
        if self.combat is not None:
            # Travel (not grinding): only fight back. Once travel is over, the
            # combat loop looks for targets where the player stands.
            self.combat.seek_targets = nav.grind or nav.done
            action = self.combat.tick(gs)
            self.state = self.combat.state
            gs.gcd_ready_at = self.combat.ready_at
            if action is not None or not self._nav_may_drive(gs):
                return action
        assert gs.player is not None
        action = nav.tick(gs.player)
        if self.combat is None or not nav.done or action is not None:
            self.state = nav.phase
        return action
