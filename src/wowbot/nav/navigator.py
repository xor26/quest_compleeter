"""Navigator: calibration, facing, stuck recovery and steering to a point or
along a route, one action per frame (openspec change add-navigation).

The brain calls :meth:`Navigator.tick` on frames where navigation may move the
player, and :meth:`Navigator.pause` on every other frame (combat, dead, no
bridge reading). Pausing releases a held forward key once and drops what combat
invalidates (facing estimate, stuck window, a half-done calibration).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from enum import Enum

from ..brain.policy import Action
from ..config import Settings
from ..perception.bridge import PlayerState
from .calibrate import Calibrator
from .coords import MapPoint, MapScale, MapScaleStore, offset_yd
from .facing import FacingTracker
from .goto import Driver, steer
from .route import Route, RouteFollower, load_route
from .stuck import StuckDetector

log = logging.getLogger(__name__)


class NavPhase(str, Enum):
    IDLE = "nav_idle"  # nothing to do (no target configured)
    CALIBRATE = "calibrate"
    TRAVEL = "travel"
    UNSTICK = "unstick"
    ARRIVED = "arrived"
    FAILED = "nav_failed"


class Navigator:
    def __init__(
        self,
        cfg: Settings,
        clock: Callable[[], float] = time.perf_counter,
        store: MapScaleStore | None = None,
        route: Route | None = None,
    ) -> None:
        self.nav = cfg.nav
        self._clock = clock
        self.store = store if store is not None else MapScaleStore(cfg.nav.scale_file)
        self.tracker = FacingTracker()
        self.driver = Driver(cfg.combat.movement, cfg.nav, self.tracker)
        self.stuck = StuckDetector(cfg.nav.stuck, cfg.combat.movement)
        self.goal: MapPoint | None = None
        self.follower: RouteFollower | None = None
        if route is None and cfg.nav.route is not None:
            route = load_route(cfg.nav.routes_dir, cfg.nav.route)
        if route is not None:
            self.follower = RouteFollower(route, cfg.nav.resume_lookahead)
            log.info("nav: route %s, %d waypoints, %s", route.name, len(route.waypoints),
                     "looped" if route.loop else "one-way")
        elif cfg.nav.goto is not None:
            self.goal = MapPoint(*cfg.nav.goto)
        self.phase = NavPhase.TRAVEL if (self.follower or self.goal) else NavPhase.IDLE
        self._calibrator: Calibrator | None = None
        self._paused = True  # the first tick counts as a resume
        self._warned_no_pos = False

    # -- what the brain asks -------------------------------------------------------

    @property
    def route(self) -> Route | None:
        return self.follower.route if self.follower else None

    @property
    def grind(self) -> bool:
        """A looped route: the combat loop looks for targets along it."""
        return self.follower is not None and self.follower.route.loop

    @property
    def done(self) -> bool:
        return self.phase in (NavPhase.IDLE, NavPhase.ARRIVED, NavPhase.FAILED)

    def snapshot(self) -> dict:
        """For session.json: what a replay needs to make the same decisions."""
        return {"scales": self.store.to_dict(), "route": self.route.to_dict() if self.route else None}

    # -- per frame -------------------------------------------------------------------

    def pause(self, now: float | None = None) -> Action | None:
        now = self._clock() if now is None else now
        if not self._paused:
            self._paused = True
            self.stuck.reset()
            if self.tracker.source != "bridge":
                self.tracker.reset()
            if self._calibrator is not None and self._calibrator.status == "running":
                self._calibrator = None  # a move cut short measures nothing
        return self.driver.stop(now, "nav: pause")

    def tick(self, p: PlayerState) -> Action | None:
        now = self._clock()
        if self.done:
            return self.driver.stop(now)
        if p.map_id is None or p.map_x is None or p.map_y is None:
            if not self._warned_no_pos:
                log.warning("nav: the bridge gives no position or map id; standing still")
                self._warned_no_pos = True
            return self.driver.stop(now, "nav: no position")
        self._warned_no_pos = False
        map_id, pos = p.map_id, (p.map_x, p.map_y)
        scale = self.store.get(map_id)
        guess = scale or MapScale(self.nav.default_map_yd, self.nav.default_map_yd / self.nav.map_aspect)
        pos_yd = offset_yd((0.0, 0.0), pos, guess)
        facing = self.tracker.observe(pos_yd, p.facing, self.driver.straight(now))

        if scale is None:
            return self._calibrate(map_id, pos, p.facing, now)

        goal = self._goal(map_id)
        if goal is None:
            return self.driver.stop(now, "nav: stop")
        if self._paused:
            self._paused = False
            if self.follower is not None:
                self.follower.resume(map_id, pos, scale)
                goal = self._goal(map_id)
                if goal is None:
                    return self.driver.stop(now, "nav: stop")

        if self.stuck.pending:
            self.phase = NavPhase.UNSTICK
            return self.stuck.next_action(self.driver, now)
        if self.stuck.check(pos_yd, self.driver.straight(now), now):
            self.phase = NavPhase.UNSTICK
            action = self.stuck.recover(self.driver, now)
            if self.stuck.gave_up:
                self.phase = NavPhase.FAILED
            return action
        self.phase = NavPhase.TRAVEL

        for _ in range(3):  # passing a waypoint steers to the next in the same frame
            final = self.follower is None or self.follower.is_last
            radius = self.nav.arrival_yd if final else self.nav.waypoint_yd
            action, arrived = steer(self.driver, self.nav, pos, (goal.x, goal.y), scale, facing,
                                    radius, now, final=final)
            if not arrived:
                return action
            if self.follower is None:
                log.info("nav: arrived at %s", goal)
                self.phase = NavPhase.ARRIVED
                return action
            self.follower.arrived()
            if self.follower.finished:
                self.phase = NavPhase.ARRIVED
                return action
            goal = self._goal(map_id)
            if goal is None:
                return self.driver.stop(now, "nav: stop")
        return None

    # -- helpers ---------------------------------------------------------------------

    def _goal(self, map_id: int) -> MapPoint | None:
        if self.follower is not None:
            self.follower.match_map(map_id)
            if self.follower.lost:
                self.phase = NavPhase.FAILED
                return None
            return self.follower.current
        assert self.goal is not None
        if self.goal.map != map_id:
            log.error("nav: the point is on map %d, the player on map %d; navigation stops",
                      self.goal.map, map_id)
            self.phase = NavPhase.FAILED
            return None
        return self.goal

    def _calibrate(self, map_id: int, pos: tuple[float, float], facing: float | None,
                   now: float) -> Action | None:
        self.phase = NavPhase.CALIBRATE
        self._paused = False
        cal = self._calibrator
        if cal is None or cal.map_id != map_id:
            log.info("nav: no scale for map %d, calibrating", map_id)
            cal = self._calibrator = Calibrator(self.nav, self.driver, map_id)
        action = cal.tick(pos, facing, now)
        if cal.status == "done" and cal.scale is not None:
            self.store.put(map_id, cal.scale)
            log.info("nav: map %d is %.0f x %.0f yd", map_id, cal.scale.width_yd, cal.scale.height_yd)
            self._calibrator = None
            self._paused = True  # pick the nearest waypoint now that distances are known
            self.phase = NavPhase.TRAVEL
        elif cal.status == "failed":
            self.phase = NavPhase.FAILED
        return action
