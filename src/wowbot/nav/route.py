"""Recorded routes: file format, recorder and waypoint follower (design 8).

``data/routes/<name>.json``::

    {"name": "goldshire-loop", "loop": true,
     "waypoints": [{"map": 1429, "x": 0.4213, "y": 0.6533}, ...]}

A looped route is a grind path; a one-way route ends at its last waypoint.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from .coords import MapPoint, MapScale, distance_yd

log = logging.getLogger(__name__)

_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")


@dataclass(slots=True)
class Route:
    name: str
    loop: bool = False
    waypoints: list[MapPoint] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "loop": self.loop,
            "waypoints": [{"map": w.map, "x": round(w.x, 6), "y": round(w.y, 6)} for w in self.waypoints],
        }

    @classmethod
    def from_dict(cls, raw: dict) -> Route:
        points = [MapPoint(int(w["map"]), float(w["x"]), float(w["y"])) for w in raw["waypoints"]]
        if not points:
            raise ValueError("a route needs at least one waypoint")
        return cls(str(raw["name"]), bool(raw.get("loop", False)), points)


def route_path(routes_dir: str | Path, name: str) -> Path:
    if not _NAME.match(name):
        raise ValueError(f"route name {name!r}: use letters, digits, '-', '_' and '.' only")
    return Path(routes_dir) / f"{name}.json"


def load_route(routes_dir: str | Path, name: str) -> Route:
    return Route.from_dict(json.loads(route_path(routes_dir, name).read_text(encoding="utf-8")))


def save_route(routes_dir: str | Path, route: Route) -> Path:
    path = route_path(routes_dir, route.name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(route.to_dict(), indent=1) + "\n", encoding="utf-8")
    return path


class RouteRecorder:
    """Adds a waypoint every ``spacing_yd`` and whenever the map changes."""

    def __init__(self, name: str, spacing_yd: float, scale_for, loop: bool = False) -> None:
        # scale_for(map_id) -> MapScale: the measured scale, or a guess.
        self.route = Route(name, loop)
        self.spacing_yd = spacing_yd
        self._scale_for = scale_for

    def add(self, map_id: int | None, x: float | None, y: float | None) -> bool:
        """Feed one decoded position; True when it became a waypoint."""
        if map_id is None or x is None or y is None:
            return False
        point = MapPoint(map_id, x, y)
        pts = self.route.waypoints
        if pts:
            last = pts[-1]
            if last.map == map_id:
                scale: MapScale = self._scale_for(map_id)
                if distance_yd((last.x, last.y), (x, y), scale) < self.spacing_yd:
                    return False
        pts.append(point)
        return True


class RouteFollower:
    """Which waypoint is current; the navigator steers to it."""

    def __init__(self, route: Route, lookahead: int) -> None:
        self.route = route
        self.lookahead = lookahead
        self.index = 0
        self.finished = False
        self.lost = False  # the player's map has no waypoint left

    @property
    def current(self) -> MapPoint:
        return self.route.waypoints[self.index]

    @property
    def is_last(self) -> bool:
        return not self.route.loop and self.index == len(self.route.waypoints) - 1

    def arrived(self) -> None:
        """The current waypoint is reached: advance, wrap or finish."""
        if self.is_last:
            self.finished = True
            log.info("nav: route %s finished", self.route.name)
            return
        self.index = (self.index + 1) % len(self.route.waypoints)

    def _ahead(self) -> list[int]:
        n = len(self.route.waypoints)
        if self.route.loop:
            return [(self.index + k) % n for k in range(n)]
        return list(range(self.index, n))

    def match_map(self, map_id: int) -> None:
        """The player is on another map than the current waypoint: skip to the
        first later waypoint on the player's map (walked into a city or cave)."""
        if self.current.map == map_id:
            return
        for i in self._ahead():
            if self.route.waypoints[i].map == map_id:
                log.info("nav: map %d, continuing at waypoint %d", map_id, i)
                self.index = i
                return
        self.lost = True
        log.error("nav: no waypoint of route %s on map %d; navigation stops", self.route.name, map_id)

    def resume(self, map_id: int, pos: tuple[float, float], scale: MapScale) -> None:
        """After a pause: the nearest of the next ``lookahead`` waypoints on this map."""
        window = [i for i in self._ahead()[: self.lookahead] if self.route.waypoints[i].map == map_id]
        if not window:
            self.match_map(map_id)
            return
        best = min(window, key=lambda i: distance_yd(pos, _xy(self.route.waypoints[i]), scale))
        if best != self.index:
            log.info("nav: resuming at waypoint %d", best)
        self.index = best


def _xy(p: MapPoint) -> tuple[float, float]:
    return p.x, p.y
