"""Replay a recorded session through the brain (and optionally perception).

The brain gets each tick's recorded targets and bridge reading, on a clock set
to the tick's recorded ``clock``, with the recorded GCD-pad seed. Actions are
compared with the recording key by key within a time tolerance, so a change
that only shifts timing by a frame or two isn't reported. See openspec change
add-session-recorder.
"""

from __future__ import annotations

import json
import random
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from ..brain.fsm import Brain
from ..brain.state import GameState
from ..config import Settings
from ..nav.coords import MapScaleStore
from ..nav.route import Route
from ..perception.types import Target
from .recorder import player_from_dict, target_from_dict

# (frame BGR at the captured size, timestamp) -> targets with reactions
Perceive = Callable[[np.ndarray, float], list[Target]]


@dataclass(slots=True, frozen=True)
class Press:
    tick: int
    clock: float
    key: str
    reason: str


@dataclass(slots=True)
class PerceptionDiff:
    tick: int
    frame: str
    recorded_hostile: int
    replayed_hostile: int


@dataclass(slots=True)
class ReplayResult:
    ticks: int = 0
    recorded: list[Press] = field(default_factory=list)
    replayed: list[Press] = field(default_factory=list)
    missing: list[Press] = field(default_factory=list)  # recorded, not replayed
    extra: list[Press] = field(default_factory=list)  # replayed, not recorded
    perception: list[PerceptionDiff] = field(default_factory=list)

    @property
    def same(self) -> bool:
        return not self.missing and not self.extra and not self.perception


def read_decisions(session: Path) -> Iterator[dict[str, Any]]:
    with (session / "decisions.jsonl").open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def session_settings(session: Path) -> Settings:
    info = json.loads((session / "session.json").read_text(encoding="utf-8"))
    return Settings.model_validate(info["settings"])


def diff_actions(
    recorded: list[Press], replayed: list[Press], tolerance: float
) -> tuple[list[Press], list[Press]]:
    """Match presses of the same key within ``tolerance`` s, in order; return the leftovers."""
    used = [False] * len(replayed)
    missing: list[Press] = []
    start = 0
    for r in recorded:
        # Presses that are used or too old for this (and every later) recorded press.
        while start < len(replayed) and (used[start] or replayed[start].clock < r.clock - tolerance):
            start += 1
        match = None
        for i in range(start, len(replayed)):
            p = replayed[i]
            if p.clock > r.clock + tolerance:
                break
            if not used[i] and p.key == r.key and abs(p.clock - r.clock) <= tolerance:
                match = i
                break
        if match is None:
            missing.append(r)
        else:
            used[match] = True
    extra = [p for i, p in enumerate(replayed) if not used[i]]
    return missing, extra


def replay_session(
    session: Path,
    settings: Settings,
    *,
    tolerance: float = 0.3,
    perceive: Perceive | None = None,
    load_frame: Callable[[Path], np.ndarray | None] | None = None,
) -> ReplayResult:
    info = json.loads((session / "session.json").read_text(encoding="utf-8"))
    scale = info.get("scale", 1.0)
    seed = info.get("seed")
    now = [0.0]
    # Same seed = same GCD pads as the live run, while the decisions stay the same.
    rng = random.Random(seed) if seed is not None else None
    # Navigation: the map scales and route the session started with; a memory-only
    # store, so a replay never writes the live scale cache.
    nav = info.get("nav") or {}
    route = Route.from_dict(nav["route"]) if nav.get("route") else None
    brain = Brain(settings, clock=lambda: now[0], rng=rng,
                  nav_store=MapScaleStore.from_dict(nav.get("scales")), nav_route=route)
    result = ReplayResult()

    for rec in read_decisions(session):
        result.ticks += 1
        now[0] = rec["clock"]
        targets = [target_from_dict(t, rec["ts"]) for t in rec["targets"]]
        if perceive is not None and rec.get("frame") and load_frame is not None:
            image = load_frame(session / rec["frame"])
            if image is not None:
                if scale != 1.0:
                    import cv2  # lazy

                    image = cv2.resize(image, None, fx=1.0 / scale, fy=1.0 / scale)
                seen = perceive(image, rec["ts"])
                before = sum(t.reaction == "hostile" for t in targets)
                after = sum(t.reaction == "hostile" for t in seen)
                if before != after:
                    result.perception.append(PerceptionDiff(rec["tick"], rec["frame"], before, after))
                targets = seen
        bridge = rec.get("bridge") or {}
        player = player_from_dict(bridge["player"]) if bridge.get("player") else None
        gs = GameState(timestamp=rec["ts"], targets=targets, player=player,
                       frame_width=rec.get("frame_width"))
        action = brain.tick(gs)
        if rec.get("action"):
            a = rec["action"]
            result.recorded.append(Press(rec["tick"], rec["clock"], a["key"], a.get("reason", "")))
        if action is not None:
            result.replayed.append(Press(rec["tick"], rec["clock"], action.key, action.reason))

    result.missing, result.extra = diff_actions(result.recorded, result.replayed, tolerance)
    return result


def format_result(result: ReplayResult) -> str:
    lines = [
        f"ticks={result.ticks} recorded actions={len(result.recorded)} replayed actions={len(result.replayed)}"
    ]
    for p in result.missing:
        lines.append(f"  tick {p.tick:6d}  recorded {p.key!r} ({p.reason}), replay did not press it")
    for p in result.extra:
        lines.append(f"  tick {p.tick:6d}  replay pressed {p.key!r} ({p.reason}), not in the recording")
    for d in result.perception:
        lines.append(
            f"  tick {d.tick:6d}  {d.frame}: hostile plates recorded {d.recorded_hostile}, "
            f"replayed {d.replayed_hostile}"
        )
    if result.same:
        lines.append("no differences")
    else:
        lines.append(
            f"{len(result.missing) + len(result.extra)} action differences, "
            f"{len(result.perception)} perception differences"
        )
    return "\n".join(lines)
