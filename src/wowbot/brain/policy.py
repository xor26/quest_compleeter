"""Rotation policy: given game state, emit at most one action.

Kept separate from the FSM so timing/GCD rules can be unit-tested without a
window, a game, or input. The global cooldown lives here: at most one action
per ``control.gcd_ms`` measured from the previous emission, plus a small pad
that never fires early (clipping the GCD would eat the keypress).
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from dataclasses import dataclass

from ..config import ControlConfig
from .state import GameState


@dataclass(slots=True)
class Action:
    key: str
    hold_ms: int
    reason: str = ""
    # A movement hold (turn, walk): held for hold_ms instead of a short tap.
    move: bool = False


class RotationPolicy:
    def __init__(
        self,
        cfg: ControlConfig,
        clock: Callable[[], float] = time.perf_counter,
        rng: random.Random | None = None,
    ) -> None:
        self.cfg = cfg
        self._clock = clock
        self._rng = rng or random.Random()
        self._index = 0
        self._ready_at = 0.0

    @property
    def ready_at(self) -> float:
        """Earliest clock reading at which the next action may be emitted."""
        return self._ready_at

    @property
    def gated(self) -> bool:
        """True while the global cooldown still holds the next action back."""
        return self._clock() < self._ready_at

    def next_action(self, state: GameState) -> Action | None:
        # TODO(openspec): gate on target range and ability cooldowns (GCD is done).
        keys = self.cfg.keybinds.rotation
        if not keys:
            return None
        now = self._clock()
        if now < self._ready_at:
            return None
        key = keys[self._index % len(keys)]
        self._index += 1  # advance only on a real emission, never while gated
        # Uniform pad within 10% of the GCD: a log-normal around gcd_ms would
        # land half its samples before the cooldown and clip the keypress.
        self._ready_at = now + (self.cfg.gcd_ms / 1000.0) * (1.0 + self._rng.random() * 0.1)
        return Action(key=key, hold_ms=self.cfg.key_hold_ms[0], reason="rotation")
