"""Measure a map's size in yards by walking (design 3).

Two good straight moves of ``calibration.hold_s`` at run speed, turning about
90 degrees in between. A move that was partly blocked moved less than it should
have, which can only make the map look bigger, so the smaller of the two widths
wins. A move shorter than ``min_move_yd`` (judged with ``default_map_yd``) is
blocked: turn and retry, up to ``attempts`` blocked moves.
"""

from __future__ import annotations

import logging
import math

from ..brain.policy import Action
from ..config import NavConfig
from .coords import MapScale, distance_yd, scale_from_move
from .goto import Driver

log = logging.getLogger(__name__)

SETTLE_S = 0.3  # the strip of the frame after the hold still shows motion
GOOD_MOVES = 2
MAX_WIDTH_YD = 50_000.0


class Calibrator:
    def __init__(self, nav: NavConfig, driver: Driver, map_id: int) -> None:
        self.nav = nav
        self.driver = driver
        self.map_id = map_id
        self.status = "running"  # running, done, failed
        self.scale: MapScale | None = None
        self._phase = "start"
        self._start: tuple[float, float] | None = None
        self._facing: float | None = None
        self._end = 0.0
        self._good: list[MapScale] = []
        self._blocked = 0

    def tick(self, pos: tuple[float, float], facing: float | None, now: float) -> Action | None:
        if self.status != "running" or self.driver.turning(now) or self.driver.busy(now):
            return None
        if self._phase == "start":
            self._start, self._facing = pos, facing
            self._end = now + self.nav.calibration.hold_s + SETTLE_S
            self._phase = "moving"
            return self.driver.forward(self.nav.calibration.hold_s * 1000.0, now, "nav: calibrate map")
        if now < self._end:
            return None
        return self._measure(pos, now)

    def _measure(self, pos: tuple[float, float], now: float) -> Action | None:
        c = self.nav.calibration
        assert self._start is not None
        guess = MapScale(self.nav.default_map_yd, self.nav.default_map_yd / self.nav.map_aspect)
        moved_guess = distance_yd(self._start, pos, guess)
        dx, dy = pos[0] - self._start[0], pos[1] - self._start[1]
        scale = scale_from_move(dx, dy, self.nav.run_speed * c.hold_s, self.nav.map_aspect, self._facing)
        if scale is None or moved_guess < c.min_move_yd or scale.width_yd > MAX_WIDTH_YD:
            self._blocked += 1
            log.warning("nav: calibration move on map %d blocked (%d/%d)", self.map_id, self._blocked, c.attempts)
            if self._blocked >= c.attempts:
                self.status = "failed"
                log.error("nav: calibration of map %d failed after %d blocked moves; navigation stops",
                          self.map_id, self._blocked)
                return None
        else:
            self._good.append(scale)
            log.info("nav: map %d calibration move %d: %.0f x %.0f yd (%s)", self.map_id,
                     len(self._good), scale.width_yd, scale.height_yd, scale.measured)
            if len(self._good) >= GOOD_MOVES:
                self.scale = min(self._good, key=lambda s: s.width_yd)
                self.status = "done"
                return None
        self._phase = "start"
        # Always the same way: after a blocked move, a new direction each time
        # (alternating would point straight back at the same wall).
        rad = math.radians(self.nav.turn_rate_deg) * c.turn_ms / 1000.0
        return self.driver.turn(rad, now, "nav: calibrate turn")
