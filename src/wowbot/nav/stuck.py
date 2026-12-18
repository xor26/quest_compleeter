"""Stuck detection and recovery ladder (design 7)."""

from __future__ import annotations

import logging
import math

from ..brain.policy import Action
from ..config import MovementConfig, StuckConfig
from .goto import Driver

log = logging.getLogger(__name__)


class StuckDetector:
    """Stuck = forward held for a whole window and less than ``min_move_yd`` moved."""

    def __init__(self, cfg: StuckConfig, keys: MovementConfig) -> None:
        self.cfg = cfg
        self.keys = keys
        self.failed = 0  # recovery steps since the last progress
        self.gave_up = False
        self._anchor: tuple[float, float, float] | None = None  # t, east, north
        self._step = 0
        self._queue: list[tuple[str, str | None]] = []
        self._turn_sign = 1.0

    def reset(self) -> None:
        """Paused or a new target: start a fresh window, drop a half-done step."""
        self._anchor = None
        self._queue = []

    def check(self, pos_yd: tuple[float, float] | None, straight: bool, now: float) -> bool:
        """Feed one frame; True when the player is stuck right now."""
        if pos_yd is None or not straight:
            self._anchor = None
            return False
        if self._anchor is None:
            self._anchor = (now, *pos_yd)
            return False
        t0, e0, n0 = self._anchor
        moved = math.hypot(pos_yd[0] - e0, pos_yd[1] - n0)
        if moved >= self.cfg.min_move_yd:
            if self.failed:
                log.info("nav: moving again after %d recovery step(s)", self.failed)
            self.failed = 0
            self._step = 0
            self._anchor = (now, *pos_yd)
            return False
        if now - t0 < self.cfg.window_s:
            return False
        self._anchor = None
        return True

    @property
    def pending(self) -> bool:
        return bool(self._queue)

    def recover(self, driver: Driver, now: float) -> Action | None:
        """Start the next recovery step; None and ``gave_up`` after ``attempts`` failures."""
        if self.failed >= self.cfg.attempts:
            if not self.gave_up:
                log.error("nav: stuck, %d recovery steps did not help; navigation stops", self.failed)
            self.gave_up = True
            return driver.stop(now, "nav: stuck, giving up")
        self.failed += 1
        k = self.keys
        ladder: list[tuple[str, str | None]] = [
            ("jump", k.jump), ("strafe left", k.strafe_left),
            ("strafe right", k.strafe_right), ("back", k.back),
        ]
        steps = [(name, key) for name, key in ladder if key is not None]
        if not steps:
            self.gave_up = True
            log.error("nav: stuck and no recovery keys are set; navigation stops")
            return driver.stop(now, "nav: stuck, giving up")
        name, key = steps[self._step % len(steps)]
        self._step += 1
        log.warning("nav: stuck, trying %s (%d/%d)", name, self.failed, self.cfg.attempts)
        if name == "jump":
            self._queue = [("tap", key)]  # forward stays held
        elif name == "back":
            # Forward would cancel the step back: release it, back off, turn ~45 degrees.
            self._turn_sign = -self._turn_sign
            self._queue = [("stop", None), ("hold", key), ("turn", None)]
        else:
            self._queue = [("hold", key)]  # strafing with forward held slides along
        return self.next_action(driver, now)

    def next_action(self, driver: Driver, now: float) -> Action | None:
        """The next queued part of the current recovery step, when the last one is over."""
        while self._queue:
            if driver.busy(now) or driver.turning(now):
                return None
            kind, key = self._queue.pop(0)
            if kind == "stop":
                action = driver.stop(now, "nav: stuck, release forward")
                if action is not None:
                    return action
            elif kind == "tap":
                return driver.tap(key, now, "nav: stuck, jump")
            elif kind == "hold":
                return driver.hold(key, self.cfg.step_ms, now, "nav: stuck, step")
            else:
                return driver.turn(self._turn_sign * math.pi / 4, now, "nav: stuck, turn")
        return None
