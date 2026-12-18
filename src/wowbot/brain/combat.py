"""Bear-only druid combat loop (openspec change add-combat-loop, iteration 1).

Sequence: Tab until a valid target -> bear form -> Faerie Fire -> Maul once
per GCD until the target is dead -> wait for combat to drop -> below
``combat.heal_below_hp``: caster form -> Rejuvenation -> Regrowth -> repeat.

Everything is driven by the bridge reading of the current frame. Without one
(offline, damaged strip) or while the player is dead, no key is sent. At most
one key per ``control.gcd_ms`` goes out, Tab and Escape included.
"""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable
from enum import Enum

from ..config import Settings
from ..perception.bridge import PlayerState, TargetState
from .policy import Action
from .state import GameState

log = logging.getLogger(__name__)


class Phase(str, Enum):
    OFFLINE = "offline"  # reported only: no bridge reading this frame
    DEAD = "dead"  # reported only: player dead or ghost
    ACQUIRE = "acquire"
    BEAR = "bear"
    PULL = "pull"
    FIGHT = "fight"
    AFTER_FIGHT = "after_fight"
    CASTER = "caster"
    HEAL = "heal"


def valid_target(t: TargetState | None) -> bool:
    return t is not None and t.hostile and not t.dead and not t.tapped_by_other


class CombatBrain:
    def __init__(
        self,
        cfg: Settings,
        clock: Callable[[], float] = time.perf_counter,
        rng: random.Random | None = None,
    ) -> None:
        self.cfg = cfg.combat
        self._rng = rng or random.Random()
        self.control = cfg.control
        self._clock = clock
        self.phase = Phase.ACQUIRE  # where the sequence is
        self.state = Phase.ACQUIRE  # what the HUD shows (adds offline/dead)
        self._ready_at = 0.0
        self._since = clock()
        self._form_pressed_at: float | None = None
        # Form we believe we are in when the client reports none (v1 clients).
        self._assumed_form = "caster"
        self._heal_started = 0.0
        self._heal_step = 0
        self._regrowth_at = 0.0

    @property
    def ready_at(self) -> float:
        return self._ready_at

    # -- helpers -----------------------------------------------------------------

    def _enter(self, phase: Phase, now: float, why: str = "") -> None:
        log.info("combat: %s -> %s%s", self.phase.value, phase.value, f" ({why})" if why else "")
        self.phase = phase
        self._since = now
        self._form_pressed_at = None

    def _press(self, key: str, reason: str, now: float) -> Action | None:
        if now < self._ready_at:
            return None
        # Same never-early pad as RotationPolicy (up to 10 % of the GCD).
        self._ready_at = now + (self.control.gcd_ms / 1000.0) * (1.0 + self._rng.random() * 0.1)
        return Action(key=key, hold_ms=self.control.key_hold_ms[0], reason=reason)

    def _form(self, p: PlayerState) -> str:
        return p.form if p.form is not None else self._assumed_form

    def _shift(self, p: PlayerState, want: str, now: float) -> Action | None:
        """Press the bear-form key toward ``want``; never twice within form_timeout_s."""
        due = self._form_pressed_at is None or now - self._form_pressed_at >= self.cfg.form_timeout_s
        if not due:
            return None
        action = self._press(self.cfg.keys.bear_form, f"{want} form", now)
        if action is not None:
            if self._form_pressed_at is not None:
                log.warning("combat: still not in %s form after %.1f s, pressing again",
                            want, self.cfg.form_timeout_s)
            self._form_pressed_at = now
            if p.form is None:
                self._assumed_form = want
        return action

    # -- entry point -------------------------------------------------------------

    def tick(self, gs: GameState) -> Action | None:
        now = self._clock()
        p = gs.player
        if p is None:
            self.state = Phase.OFFLINE
            return None
        if p.dead or p.ghost:
            self.state = Phase.DEAD
            if self.phase is not Phase.ACQUIRE:
                self._enter(Phase.ACQUIRE, now, "player dead")
            self._assumed_form = "caster"  # dying drops the form
            return None
        action = None
        for _ in range(4):  # a phase may hand over to the next within one frame
            before = self.phase
            action = getattr(self, f"_{self.phase.value}")(p, gs, now)
            if action is not None or self.phase is before:
                break
        self.state = self.phase
        return action

    # -- phases ------------------------------------------------------------------

    def _acquire(self, p: PlayerState, gs: GameState, now: float) -> Action | None:
        if valid_target(p.target):
            self._enter(Phase.BEAR, now, "target found")
            return None
        if p.target is not None:
            return self._press(self.cfg.keys.clear_target, "clear invalid target", now)
        if self.cfg.tab_needs_plate and not any(t.reaction == "hostile" for t in gs.targets):
            return None
        return self._press(self.control.keybinds.target, "find target", now)

    def _bear(self, p: PlayerState, gs: GameState, now: float) -> Action | None:
        if not valid_target(p.target):
            self._enter(Phase.ACQUIRE, now, "target lost")
            return None
        if self._form(p) == "bear":
            self._enter(Phase.PULL, now)
            return None
        return self._shift(p, "bear", now)

    def _pull(self, p: PlayerState, gs: GameState, now: float) -> Action | None:
        if not valid_target(p.target):
            self._enter(Phase.ACQUIRE, now, "target lost")
            return None
        action = self._press(self.cfg.keys.faerie_fire, "faerie fire", now)
        if action is not None:
            self._enter(Phase.FIGHT, now)
        return action

    def _fight(self, p: PlayerState, gs: GameState, now: float) -> Action | None:
        t = p.target
        if t is None or t.dead or not t.hostile:
            self._enter(Phase.AFTER_FIGHT, now, "target dead" if t is not None and t.dead else "target gone")
            return None
        if now - self._since >= self.cfg.fight_timeout_s:
            action = self._press(self.cfg.keys.clear_target, "fight timeout", now)
            if action is not None:
                log.warning("combat: fight timeout after %.0f s", self.cfg.fight_timeout_s)
                self._enter(Phase.AFTER_FIGHT, now, "fight timeout")
            return action
        return self._press(self.cfg.keys.maul, "maul", now)

    def _after_fight(self, p: PlayerState, gs: GameState, now: float) -> Action | None:
        waited = now - self._since >= self.cfg.after_fight_s
        if p.in_combat:
            if waited:
                self._enter(Phase.ACQUIRE, now, "still in combat")
            return None
        if p.hp_pct is None:
            if waited:
                self._enter(Phase.ACQUIRE, now, "health unknown, heal skipped")
            return None
        if p.hp_pct < self.cfg.heal_below_hp:
            self._heal_started = now
            self._enter(Phase.CASTER, now, f"hp {p.hp_pct:.0f} %")
        else:
            self._enter(Phase.ACQUIRE, now)
        return None

    def _heal_over(self, p: PlayerState, now: float) -> bool:
        if now - self._heal_started >= self.cfg.heal_timeout_s:
            log.warning("combat: heal timeout after %.0f s", self.cfg.heal_timeout_s)
            self._enter(Phase.ACQUIRE, now, "heal timeout")
            return True
        return False

    def _caster(self, p: PlayerState, gs: GameState, now: float) -> Action | None:
        if p.in_combat:
            self._enter(Phase.ACQUIRE, now, "attacked while healing")
            return None
        if self._heal_over(p, now):
            return None
        if self._form(p) == "caster":
            self._heal_step = 0
            self._enter(Phase.HEAL, now)
            return None
        return self._shift(p, "caster", now)

    def _heal(self, p: PlayerState, gs: GameState, now: float) -> Action | None:
        if self._heal_step < 2 and p.in_combat:
            self._enter(Phase.ACQUIRE, now, "attacked while healing")
            return None
        if self._heal_over(p, now):
            return None
        if self._heal_step == 0:
            action = self._press(self.cfg.keys.rejuvenation, "rejuvenation", now)
            if action is not None:
                self._heal_step = 1
            return action
        if self._heal_step == 1:
            action = self._press(self.cfg.keys.regrowth, "regrowth", now)
            if action is not None:
                self._heal_step = 2
                self._regrowth_at = now
            return action
        # Step 2: wait out the Regrowth cast.
        if now - self._regrowth_at >= self.cfg.regrowth_cast_ms / 1000.0 and not p.casting:
            self._enter(Phase.ACQUIRE, now, "healed")
        return None
