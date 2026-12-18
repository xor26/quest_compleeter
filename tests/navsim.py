"""A simulated player for navigation tests: held keys move and turn it on a map.

Keys follow ``InputController`` semantics: a movement hold of a held key moves
its release, a 0 ms movement hold releases it, other actions are taps. The
player runs at 7 yd/s, turns at 180 deg/s, walks back at 4.5 yd/s and strafes
at 7 yd/s. ``blocked(old, new)`` (positions in yards east/south) stops a move;
a jump in progress passes walls for which ``jumpable(old, new)`` is true.
"""

from __future__ import annotations

import math
from dataclasses import replace

from wowbot.brain.state import GameState
from wowbot.perception.bridge import PlayerState

BASE = PlayerState(
    counter=0, hp_pct=100.0, level=10, in_combat=False, dead=False,
    ghost=False, power_pct=100, power_type="mana", casting=False, channeling=False,
    target=None, target_available=True, in_range=None, gcd_s=None, spells=(),
    map_x=None, map_y=None, map_id=None, facing=None, ui_error=None, ui_error_seq=0,
    free_bag_slots=None, mana_pct=100.0, form="caster",
)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class SimPlayer:
    def __init__(
        self,
        east: float = 1000.0,
        south: float = 1000.0,
        facing: float = 0.0,
        map_id: int = 1429,
        width_yd: float = 3000.0,
        height_yd: float = 2000.0,
        report_facing: bool = True,
        blocked=None,
        jumpable=None,
    ) -> None:
        self.east, self.south, self.facing = east, south, facing
        self.map_id, self.width_yd, self.height_yd = map_id, width_yd, height_yd
        self.report_facing = report_facing
        self.blocked = blocked or (lambda old, new: False)
        self.jumpable = jumpable or (lambda old, new: False)
        self.held: dict[str, float] = {}
        self.jump_until = 0.0
        self.actions: list = []
        self.in_combat = False

    # -- input ---------------------------------------------------------------------

    def apply(self, action, now: float) -> None:
        self.actions.append(action)
        if action.key == "space":
            self.jump_until = now + 0.6
        if action.move:
            if action.key in self.held or action.hold_ms > 0:
                self.held[action.key] = now + action.hold_ms / 1000.0
        else:
            self.held[action.key] = now + 0.06

    def down(self, key: str, now: float) -> bool:
        return self.held.get(key, 0.0) > now

    # -- physics ---------------------------------------------------------------------

    def advance(self, t0: float, t1: float, dt: float = 0.005) -> None:
        t = t0
        while t < t1 - 1e-9:
            step = min(dt, t1 - t)
            if self.down("a", t):
                self.facing += math.pi * step
            if self.down("d", t):
                self.facing -= math.pi * step
            self.facing %= 2 * math.pi
            fwd = (7.0 if self.down("w", t) else 0.0) - (4.5 if self.down("s", t) else 0.0)
            if self.down("w", t) and self.down("s", t):
                fwd = 0.0
            # Heading θ moves (-sin θ, cos θ) east/north, i.e. (-sin θ, -cos θ) east/south.
            de = -math.sin(self.facing) * fwd * step
            ds = -math.cos(self.facing) * fwd * step
            side = (7.0 if self.down("q", t) else 0.0) - (7.0 if self.down("e", t) else 0.0)
            # Strafe left = heading + 90°.
            de += -math.sin(self.facing + math.pi / 2) * side * step
            ds += -math.cos(self.facing + math.pi / 2) * side * step
            old, new = (self.east, self.south), (self.east + de, self.south + ds)
            if (de or ds) and (not self.blocked(old, new) or (t < self.jump_until and self.jumpable(old, new))):
                self.east, self.south = new
            t += step
        for key in [k for k, until in self.held.items() if until <= t1]:
            del self.held[key]

    # -- what the bridge would paint --------------------------------------------------

    def player(self, **kw) -> PlayerState:
        return replace(
            BASE,
            map_id=self.map_id,
            map_x=self.east / self.width_yd,
            map_y=self.south / self.height_yd,
            facing=self.facing if self.report_facing else None,
            in_combat=self.in_combat,
            **kw,
        )

    def map_xy(self, east: float, south: float) -> tuple[float, float]:
        return east / self.width_yd, south / self.height_yd

    def dist_to(self, east: float, south: float) -> float:
        return math.hypot(self.east - east, self.south - south)


def run(brain, sim: SimPlayer, clock: Clock, seconds: float, fps: float = 20.0,
        targets=None, until=None, **player_kw) -> None:
    """Drive ``brain`` (a Brain or a Navigator) against ``sim`` for ``seconds``."""
    end = clock.now + seconds
    while clock.now < end:
        t = clock.now
        p = sim.player(**player_kw)
        if hasattr(brain, "nav") and hasattr(brain, "combat"):
            action = brain.tick(GameState(timestamp=t, player=p, targets=list(targets or [])))
        else:
            action = brain.tick(p)
        if action is not None:
            sim.apply(action, t)
        sim.advance(t, t + 1.0 / fps)
        clock.now = t + 1.0 / fps
        if until is not None and until():
            return
