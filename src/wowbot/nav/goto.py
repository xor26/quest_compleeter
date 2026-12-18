"""Go to a point: held-key bookkeeping and steering (design 5-6).

One action per frame. Movement actions are holds (``Action.move``); a hold of a
key that is already down moves its release (``InputController.hold``), and a
0 ms hold releases it, so forward stays down across refreshes and stops when
navigation says so.
"""

from __future__ import annotations

import math

from ..brain.policy import Action
from ..config import MovementConfig, NavConfig
from .coords import MapScale, angle_error, bearing, distance_yd
from .facing import FacingTracker

TURN_SETTLE_S = 0.1  # position/facing of the frame after a turn still lags
REFRESH_S = 0.4  # extend forward when less than this is left of its hold
MIN_TURN_MS = 40
TURN_DEADBAND = math.radians(8)
STOP_ANGLE = math.radians(60)
STOP_ANGLE_NEAR = math.radians(30)
NEAR_YD = 10.0


class Driver:
    """Which movement keys we hold until when, by the brain's clock."""

    def __init__(self, keys: MovementConfig, nav: NavConfig, tracker: FacingTracker) -> None:
        self.keys = keys
        self.turn_rate = math.radians(nav.turn_rate_deg)
        self.tracker = tracker
        self.forward_until = 0.0
        self.turn_until = 0.0
        self.other_until = 0.0  # jump, strafe, back: nothing else until it is over

    def forward_held(self, now: float) -> bool:
        return now < self.forward_until

    def turning(self, now: float) -> bool:
        return now < self.turn_until + TURN_SETTLE_S

    def busy(self, now: float) -> bool:
        return now < self.other_until

    def straight(self, now: float) -> bool:
        return self.forward_held(now) and not self.turning(now) and not self.busy(now)

    def forward(self, ms: float, now: float, reason: str) -> Action | None:
        if self.keys.forward is None:
            return None
        ms = max(1, int(ms))
        self.forward_until = now + ms / 1000.0
        return Action(key=self.keys.forward, hold_ms=ms, reason=reason, move=True)

    def stop(self, now: float, reason: str = "stop") -> Action | None:
        """Release forward if we hold it (a 0 ms hold ends a held key)."""
        if not self.forward_held(now) or self.keys.forward is None:
            return None
        self.forward_until = now
        return Action(key=self.keys.forward, hold_ms=0, reason=reason, move=True)

    def turn(self, signed_rad: float, now: float, reason: str) -> Action | None:
        """+ left, - right; the facing estimate follows by dead reckoning."""
        key = self.keys.turn_left if signed_rad > 0 else self.keys.turn_right
        if key is None:
            return None
        ms = max(MIN_TURN_MS, int(abs(signed_rad) / self.turn_rate * 1000.0))
        self.turn_until = now + ms / 1000.0
        self.tracker.turned(math.copysign(ms / 1000.0 * self.turn_rate, signed_rad))
        return Action(key=key, hold_ms=ms, reason=reason, move=True)

    def hold(self, key: str, ms: int, now: float, reason: str) -> Action:
        self.other_until = now + ms / 1000.0 + TURN_SETTLE_S
        return Action(key=key, hold_ms=ms, reason=reason, move=True)

    def tap(self, key: str, now: float, reason: str, hold_ms: int = 60) -> Action:
        self.other_until = now + 0.5  # a jump lasts about this long
        return Action(key=key, hold_ms=hold_ms, reason=reason, move=True)


def steer(
    driver: Driver,
    nav: NavConfig,
    pos: tuple[float, float],
    target: tuple[float, float],
    scale: MapScale,
    facing: float | None,
    radius: float,
    now: float,
    final: bool = True,
) -> tuple[Action | None, bool]:
    """One frame toward ``target``: (action, arrived). Arriving at a ``final``
    point releases forward; an intermediate waypoint keeps it held."""
    dist = distance_yd(pos, target, scale)
    if dist <= radius:
        return (driver.stop(now, "nav: arrived") if final else None), True
    if driver.busy(now):
        return None, False
    if facing is None:
        # Learn the heading by walking (design 4): forward until the tracker has one.
        if not driver.forward_held(now) or driver.forward_until - now < REFRESH_S:
            return driver.forward(nav.facing_probe_ms, now, "nav: probe facing"), False
        return None, False
    err = angle_error(bearing(pos, target, scale), facing)
    stop_angle = STOP_ANGLE_NEAR if dist < NEAR_YD else STOP_ANGLE
    if abs(err) > stop_angle and driver.forward_held(now):
        return driver.stop(now, "nav: stop to turn"), False
    if abs(err) > TURN_DEADBAND and not driver.turning(now):
        side = "left" if err > 0 else "right"
        return driver.turn(err, now, f"nav: turn {side} {math.degrees(abs(err)):.0f} deg"), False
    if abs(err) <= stop_angle:
        ms = min(nav.forward_hold_ms, dist / nav.run_speed * 1000.0)
        held = driver.forward_held(now)
        # Near the point the hold is short: only extend when it adds real time.
        if not held or (
            driver.forward_until - now < REFRESH_S and now + ms / 1000.0 - driver.forward_until > 0.15
        ):
            return driver.forward(ms, now, f"nav: forward {dist:.0f} yd"), False
    return None, False
