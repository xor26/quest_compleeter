"""Map units, yards and headings (openspec change add-navigation, design 2-3).

Map x grows east and y grows south, both 0..1 across the map the bridge's
``map_id`` names. WoW facing is 0 north and grows counterclockwise, so heading
θ moves (-sin θ, cos θ) in (east, north) yards, and a positive heading error
means "turn left".
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import asdict, dataclass
from pathlib import Path

log = logging.getLogger(__name__)

TAU = 2.0 * math.pi


@dataclass(slots=True, frozen=True)
class MapPoint:
    map: int
    x: float
    y: float


@dataclass(slots=True, frozen=True)
class MapScale:
    width_yd: float  # yards across map x = 0..1
    height_yd: float  # yards across map y = 0..1
    measured: str = "width"  # "width" (height from the aspect), "both", or "set"


def offset_yd(a: tuple[float, float], b: tuple[float, float], scale: MapScale) -> tuple[float, float]:
    """(east, north) yards from map position a to b."""
    return (b[0] - a[0]) * scale.width_yd, -(b[1] - a[1]) * scale.height_yd


def distance_yd(a: tuple[float, float], b: tuple[float, float], scale: MapScale) -> float:
    east, north = offset_yd(a, b, scale)
    return math.hypot(east, north)


def heading_of(east: float, north: float) -> float:
    """WoW facing (0 north, counterclockwise) of a displacement, 0..2π."""
    return math.atan2(-east, north) % TAU


def bearing(a: tuple[float, float], b: tuple[float, float], scale: MapScale) -> float:
    return heading_of(*offset_yd(a, b, scale))


def angle_error(target: float, facing: float) -> float:
    """target - facing wrapped to (-π, π]; positive = turn left."""
    e = (target - facing) % TAU
    return e - TAU if e > math.pi else e


def scale_from_move(
    dx: float,
    dy: float,
    distance: float,
    aspect: float,
    facing: float | None = None,
) -> MapScale | None:
    """Map scale from a straight move of ``distance`` yards that changed the map
    position by (dx, dy). With the facing of a diagonal move both axes are
    measured; otherwise height = width / aspect. None if the move is degenerate."""
    if facing is not None:
        s, c = abs(math.sin(facing)), abs(math.cos(facing))
        if s >= 0.3 and c >= 0.3 and abs(dx) > 1e-6 and abs(dy) > 1e-6:
            return MapScale(distance * s / abs(dx), distance * c / abs(dy), "both")
    norm = math.hypot(dx, dy / aspect)
    if norm <= 1e-9:
        return None
    width = distance / norm
    return MapScale(width, width / aspect, "width")


class MapScaleStore:
    """Measured scales per map id, cached in a JSON file (None path = memory only)."""

    def __init__(self, path: str | Path | None, initial: dict[int, MapScale] | None = None) -> None:
        self.path = Path(path) if path is not None else None
        self._scales: dict[int, MapScale] = dict(initial or {})
        if self.path is not None and self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                for key, value in raw.items():
                    self._scales[int(key)] = MapScale(
                        float(value["width_yd"]), float(value["height_yd"]),
                        str(value.get("measured", "width")),
                    )
            except (ValueError, KeyError, TypeError) as exc:
                log.error("nav: ignoring unreadable %s: %s", self.path, exc)

    def get(self, map_id: int) -> MapScale | None:
        return self._scales.get(map_id)

    def put(self, map_id: int, scale: MapScale) -> None:
        self._scales[map_id] = scale
        self._save()

    def forget(self, map_id: int) -> bool:
        found = self._scales.pop(map_id, None) is not None
        if found:
            self._save()
        return found

    def items(self) -> list[tuple[int, MapScale]]:
        return sorted(self._scales.items())

    def to_dict(self) -> dict[str, dict]:
        return {str(k): asdict(v) for k, v in self.items()}

    @classmethod
    def from_dict(cls, raw: dict | None) -> MapScaleStore:
        """A memory-only store (replay) from :meth:`to_dict` output."""
        scales = {
            int(k): MapScale(float(v["width_yd"]), float(v["height_yd"]), str(v.get("measured", "width")))
            for k, v in (raw or {}).items()
        }
        return cls(None, scales)

    def _save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.path)
