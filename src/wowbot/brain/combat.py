"""Bear-only druid combat loop (openspec change add-combat-loop, iteration 1).

Sequence: Tab until a valid target -> bear form -> Faerie Fire -> Maul once
per GCD until the target is dead -> wait for combat to drop -> loot -> below
``combat.heal_below_hp``: caster form -> Rejuvenation -> Regrowth -> eat/drink
if low -> repeat. In a fight: the emergency key below ``emergency.below_hp``,
and one turn or forward step per new "not in front" / "out of range" error.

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
    REST = "rest"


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
        # Form we believe we are in while the strip reports none (form unavailable).
        self._assumed_form = "caster"
        self._heal_started = 0.0
        self._heal_step = 0
        self._regrowth_at = 0.0
        self._move_until = 0.0  # no key until a movement hold is over
        self._err_seq: int | None = None  # UI error sequence already handled
        self._emergency_at: float | None = None
        self._looted = False
        self._loot_at: float | None = None
        self._need_heal = False
        self._rest_eat = False
        self._rest_drink = False
        self._rest_step = 0
        # False while navigation travels (one-way route or a point): Tab only
        # when something attacks us, never to pick a fight on the way.
        self.seek_targets = True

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
        if now < self._ready_at or now < self._move_until:
            return None
        # Same never-early pad as RotationPolicy (up to 10 % of the GCD).
        self._ready_at = now + (self.control.gcd_ms / 1000.0) * (1.0 + self._rng.random() * 0.1)
        return Action(key=key, hold_ms=self.control.key_hold_ms[0], reason=reason)

    def _move(self, key: str, hold_ms: int, reason: str, now: float) -> Action | None:
        """A movement hold: not GCD-gated, but nothing else goes out until it is over."""
        if now < self._move_until:
            return None
        self._move_until = now + hold_ms / 1000.0 + 0.15
        return Action(key=key, hold_ms=hold_ms, reason=reason, move=True)

    def _emergency(self, p: PlayerState, now: float) -> Action | None:
        e = self.cfg.emergency
        if e.key is None or p.hp_pct is None or p.hp_pct >= e.below_hp:
            return None
        if self._emergency_at is not None and now - self._emergency_at < e.cooldown_s:
            return None
        action = self._press(e.key, f"emergency at {p.hp_pct:.0f} %", now)
        if action is not None:
            self._emergency_at = now
            log.warning("combat: emergency key at %.0f %% health", p.hp_pct)
        return action

    def _turn_side(self, gs: GameState) -> str:
        """Side of the hostile plate nearest the screen centre; default_turn if none."""
        hostile = [t for t in gs.targets if t.reaction == "hostile"]
        if not hostile or not gs.frame_width:
            return self.cfg.movement.default_turn
        mid = gs.frame_width / 2.0
        nearest = min(hostile, key=lambda t: abs(t.center[0] - mid))
        return "left" if nearest.center[0] < mid else "right"

    def _correct(self, p: PlayerState, gs: GameState, now: float) -> Action | None:
        """One facing or range step per new UI error since the pull."""
        if self._err_seq is None or p.ui_error_seq == self._err_seq:
            return None
        self._err_seq = p.ui_error_seq
        m = self.cfg.movement
        if p.ui_error == "not_in_front":
            side = self._turn_side(gs)
            key = m.turn_left if side == "left" else m.turn_right
            if key is not None:
                return self._move(key, m.turn_step_ms, f"turn {side}: not in front", now)
        elif p.ui_error == "out_of_range" and m.forward is not None:
            return self._move(m.forward, m.forward_step_ms, "forward: out of range", now)
        return None

    def _rest_needs(self, p: PlayerState) -> tuple[bool, bool]:
        r = self.cfg.rest
        eat = r.eat_key is not None and p.hp_pct is not None and p.hp_pct < r.eat_below_hp
        drink = r.drink_key is not None and p.mana_pct is not None and p.mana_pct < r.drink_below_mana
        return eat, drink

    def _start_rest(self, eat: bool, drink: bool, now: float) -> None:
        self._rest_eat, self._rest_drink, self._rest_step = eat, drink, 0
        self._enter(Phase.REST, now, " and ".join(w for w, f in (("eat", eat), ("drink", drink)) if f))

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
        for _ in range(6):  # a phase may hand over to the next within one frame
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
        if not self.seek_targets and not p.in_combat:
            return None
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
        action = self._emergency(p, now)
        if action is not None:
            return action
        action = self._press(self.cfg.keys.faerie_fire, "faerie fire", now)
        if action is not None:
            self._err_seq = p.ui_error_seq  # errors from before the pull are not ours
            self._enter(Phase.FIGHT, now)
        return action

    def _fight(self, p: PlayerState, gs: GameState, now: float) -> Action | None:
        t = p.target
        if t is None or t.dead or not t.hostile:
            self._looted = False
            self._loot_at = None
            self._enter(Phase.AFTER_FIGHT, now, "target dead" if t is not None and t.dead else "target gone")
            return None
        if now - self._since >= self.cfg.fight_timeout_s:
            action = self._press(self.cfg.keys.clear_target, "fight timeout", now)
            if action is not None:
                log.warning("combat: fight timeout after %.0f s", self.cfg.fight_timeout_s)
                self._looted = True  # nothing of ours to loot
                self._loot_at = None
                self._enter(Phase.AFTER_FIGHT, now, "fight timeout")
            return action
        action = self._emergency(p, now) or self._correct(p, gs, now)
        if action is not None:
            return action
        return self._press(self.cfg.keys.maul, "maul", now)

    def _after_fight(self, p: PlayerState, gs: GameState, now: float) -> Action | None:
        waited = now - self._since >= self.cfg.after_fight_s
        if p.in_combat:
            if waited:
                self._enter(Phase.ACQUIRE, now, "still in combat")
            return None
        loot = self.cfg.loot
        if loot.key is not None and not self._looted and p.target is not None and p.target.dead:
            action = self._press(loot.key, "loot", now)
            if action is not None:
                self._looted = True
                self._loot_at = now
            return action
        if self._loot_at is not None and now - self._loot_at < loot.wait_s:
            return None
        if p.hp_pct is None:
            if waited:
                self._enter(Phase.ACQUIRE, now, "health unknown, heal skipped")
            return None
        self._need_heal = p.hp_pct < self.cfg.heal_below_hp
        eat, drink = self._rest_needs(p)
        if self._need_heal or eat or drink:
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
            if self._need_heal:
                self._heal_step = 0
                self._enter(Phase.HEAL, now)
            else:
                eat, drink = self._rest_needs(p)
                if eat or drink:
                    self._start_rest(eat, drink, now)
                else:
                    self._enter(Phase.ACQUIRE, now, "nothing to do in caster form")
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
            eat, drink = self._rest_needs(p)
            if eat or drink:
                self._start_rest(eat, drink, now)
            else:
                self._enter(Phase.ACQUIRE, now, "healed")
        return None

    def _rest(self, p: PlayerState, gs: GameState, now: float) -> Action | None:
        r = self.cfg.rest
        if p.in_combat:
            self._enter(Phase.ACQUIRE, now, "attacked while resting")
            return None
        if now - self._since >= r.timeout_s:
            log.warning("combat: rest timeout after %.0f s", r.timeout_s)
            self._enter(Phase.ACQUIRE, now, "rest timeout")
            return None
        if self._rest_step == 0:
            self._rest_step = 1
            if self._rest_eat and r.eat_key is not None:
                action = self._press(r.eat_key, "eat", now)
                if action is None:
                    self._rest_step = 0  # gated: try again next frame
                return action
        if self._rest_step == 1:
            self._rest_step = 2
            if self._rest_drink and r.drink_key is not None:
                action = self._press(r.drink_key, "drink", now)
                if action is None:
                    self._rest_step = 1
                return action
        hp_ok = not self._rest_eat or (p.hp_pct is not None and p.hp_pct >= r.until_hp)
        mana_ok = not self._rest_drink or (p.mana_pct is not None and p.mana_pct >= r.until_mana)
        if hp_ok and mana_ok:
            self._enter(Phase.ACQUIRE, now, "rested")
        return None
