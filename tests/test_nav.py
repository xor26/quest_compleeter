"""Navigation (openspec change add-navigation) against a simulated player."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from navsim import Clock, SimPlayer, run
from wowbot.config import Settings
from wowbot.nav.coords import (
    MapPoint,
    MapScale,
    MapScaleStore,
    angle_error,
    bearing,
    distance_yd,
    scale_from_move,
)
from wowbot.nav.facing import FacingTracker
from wowbot.nav.navigator import Navigator, NavPhase
from wowbot.nav.route import Route, RouteFollower, RouteRecorder, load_route, save_route

TRUE = MapScale(3000.0, 2000.0)


def settings(nav: dict | None = None, movement: dict | None = None, combat: dict | None = None) -> Settings:
    raw = {"bridge": {"enabled": True}, "nav": {"enabled": True, **(nav or {})}}
    if movement or combat is not None:
        raw["combat"] = {**(combat or {}), "movement": movement or {}}
    return Settings.model_validate(raw)


def nav_for(sim: SimPlayer, clock: Clock, goal_yd=None, scale=TRUE, route=None, **nav) -> Navigator:
    cfg_nav = dict(nav)
    if goal_yd is not None:
        cfg_nav["goto"] = [sim.map_id, *sim.map_xy(*goal_yd)]
    store = MapScaleStore(None, {sim.map_id: scale} if scale is not None else None)
    return Navigator(settings(cfg_nav), clock=clock, store=store, route=route)


# -- coords ------------------------------------------------------------------------


def test_bearing_follows_wow_facing() -> None:
    s = MapScale(1000, 1000)
    here = (0.5, 0.5)
    assert bearing(here, (0.5, 0.4), s) == pytest.approx(0.0)  # north (y grows south)
    assert bearing(here, (0.4, 0.5), s) == pytest.approx(math.pi / 2)  # west: turn left
    assert bearing(here, (0.5, 0.6), s) == pytest.approx(math.pi)
    assert bearing(here, (0.6, 0.5), s) == pytest.approx(3 * math.pi / 2)  # east
    assert angle_error(0.1, 2 * math.pi - 0.1) == pytest.approx(0.2)  # across north: left
    assert angle_error(2 * math.pi - 0.1, 0.1) == pytest.approx(-0.2)


def test_distance_uses_both_axes() -> None:
    assert distance_yd((0.0, 0.0), (0.01, 0.0), TRUE) == pytest.approx(30.0)
    assert distance_yd((0.0, 0.0), (0.0, 0.01), TRUE) == pytest.approx(20.0)


def test_scale_from_move_with_and_without_facing() -> None:
    # 21 yd heading north-west (45°): east -14.85, north +14.85.
    theta = math.pi / 4
    d = 21.0
    dx = -d * math.sin(theta) / TRUE.width_yd
    dy = -d * math.cos(theta) / TRUE.height_yd
    both = scale_from_move(dx, dy, d, aspect=1.5, facing=theta)
    assert both.measured == "both"
    assert (both.width_yd, both.height_yd) == pytest.approx((3000, 2000))
    width_only = scale_from_move(dx, dy, d, aspect=1.5)
    assert width_only.measured == "width"
    assert (width_only.width_yd, width_only.height_yd) == pytest.approx((3000, 2000))
    # Heading due north: facing cannot measure the width, the aspect is used.
    north = scale_from_move(0.0, -d / 2000, d, aspect=1.5, facing=0.0)
    assert north.measured == "width" and north.height_yd == pytest.approx(2000)
    assert scale_from_move(0.0, 0.0, d, aspect=1.5) is None


def test_scale_store_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "map_scale.json"
    store = MapScaleStore(path)
    store.put(1429, MapScale(3000, 2000, "both"))
    again = MapScaleStore(path)
    assert again.get(1429) == MapScale(3000, 2000, "both")
    assert MapScaleStore.from_dict(again.to_dict()).get(1429) == again.get(1429)
    assert again.forget(1429) and MapScaleStore(path).get(1429) is None
    path.write_text("{not json", encoding="utf-8")
    assert MapScaleStore(path).items() == []  # unreadable cache: ignored, logged


# -- facing ------------------------------------------------------------------------


def test_facing_from_bridge_wins() -> None:
    t = FacingTracker()
    assert t.observe((0, 0), 1.0, straight=True) == pytest.approx(1.0)
    assert t.source == "bridge"


def test_facing_estimated_from_movement_and_turns() -> None:
    t = FacingTracker(min_span_yd=2.0)
    assert t.observe((0.0, 0.0), None, straight=True) is None
    assert t.observe((-1.0, 0.0), None, straight=True) is None  # 1 yd: not enough yet
    assert t.observe((-2.5, 0.0), None, straight=True) == pytest.approx(math.pi / 2)  # west
    t.turned(-math.pi / 2)  # right 90°: now north
    assert t.estimate == pytest.approx(0.0) and t.source == "turned"
    # Not straight (turning): samples are not used.
    assert t.observe((-2.5, 5.0), None, straight=False) == pytest.approx(0.0)
    t.reset()
    assert t.estimate is None


# -- go to point ---------------------------------------------------------------------


@pytest.mark.parametrize("report_facing", [True, False])
def test_goto_point_150_yd(report_facing: bool) -> None:
    clock = Clock()
    sim = SimPlayer(facing=1.0, report_facing=report_facing)
    goal = (1100.0, 890.0)  # ~149 yd north-east
    nav = nav_for(sim, clock, goal_yd=goal)
    run(nav, sim, clock, 60, until=lambda: nav.phase is NavPhase.ARRIVED)
    assert nav.phase is NavPhase.ARRIVED
    assert sim.dist_to(*goal) <= 3.0 + 0.5
    run(nav, sim, clock, 1.5)  # forward was released at arrival
    assert not sim.down("w", clock.now)
    assert sim.dist_to(*goal) <= 3.5


def test_goto_turns_around_before_running() -> None:
    clock = Clock()
    sim = SimPlayer(facing=0.0)  # facing north, goal due south
    goal = (1000.0, 1060.0)
    nav = nav_for(sim, clock, goal_yd=goal)
    run(nav, sim, clock, 30, until=lambda: nav.phase is NavPhase.ARRIVED)
    assert nav.phase is NavPhase.ARRIVED
    assert sim.actions[0].key in ("a", "d")  # turns in place first, no run north
    assert sim.south >= 1000.0 - 1.0


def test_goto_other_map_fails_without_moving() -> None:
    clock = Clock()
    sim = SimPlayer()
    nav = Navigator(settings({"goto": [999, 0.5, 0.5]}), clock=clock,
                    store=MapScaleStore(None, {1429: TRUE}))
    run(nav, sim, clock, 2)
    assert nav.phase is NavPhase.FAILED and sim.actions == []


def test_no_position_stands_still() -> None:
    clock = Clock()
    sim = SimPlayer()
    nav = nav_for(sim, clock, goal_yd=(1100.0, 1000.0))
    run(nav, sim, clock, 1)
    assert sim.actions  # started moving
    sim.map_id = None  # e.g. an instance: no position
    run(nav, sim, clock, 1.5)
    assert not sim.down("w", clock.now)


def test_forward_is_refreshed_not_repressed() -> None:
    """A 150 yd run is one forward press plus extensions, well under the action limit."""
    clock = Clock()
    sim = SimPlayer(facing=math.pi / 2)  # facing west
    goal = (850.0, 1000.0)
    nav = nav_for(sim, clock, goal_yd=goal)
    run(nav, sim, clock, 40, until=lambda: nav.phase is NavPhase.ARRIVED)
    forward = [a for a in sim.actions if a.key == "w"]
    assert nav.phase is NavPhase.ARRIVED
    assert 10 <= len(forward) <= 60  # ~21 s of running: one refresh per ~0.6 s
    assert forward[-1].hold_ms == 0  # the stop


# -- calibration -----------------------------------------------------------------------


@pytest.mark.parametrize(("facing", "report", "tol"), [(0.7, True, 0.02), (0.7, False, 0.03)])
def test_calibration_measures_the_map(facing: float, report: bool, tol: float) -> None:
    clock = Clock()
    sim = SimPlayer(facing=facing, report_facing=report)
    nav = nav_for(sim, clock, goal_yd=(1100.0, 900.0), scale=None)
    run(nav, sim, clock, 15, until=lambda: nav.store.get(1429) is not None)
    scale = nav.store.get(1429)
    assert scale is not None
    assert scale.width_yd == pytest.approx(3000, rel=tol)
    assert scale.height_yd == pytest.approx(2000, rel=tol)
    run(nav, sim, clock, 60, until=lambda: nav.phase is NavPhase.ARRIVED)
    assert nav.phase is NavPhase.ARRIVED


def test_calibration_writes_the_cache(tmp_path: Path) -> None:
    clock = Clock()
    sim = SimPlayer(facing=0.7)
    path = tmp_path / "map_scale.json"
    nav = Navigator(settings({"goto": [1429, 0.4, 0.4], "scale_file": str(path)}), clock=clock)
    run(nav, sim, clock, 15, until=lambda: nav.store.get(1429) is not None)
    assert "1429" in json.loads(path.read_text(encoding="utf-8"))


def test_calibration_blocked_fails_after_attempts(caplog) -> None:
    clock = Clock()
    sim = SimPlayer(blocked=lambda old, new: True)
    nav = nav_for(sim, clock, goal_yd=(1100.0, 900.0), scale=None)
    run(nav, sim, clock, 30, until=lambda: nav.phase is NavPhase.FAILED)
    assert nav.phase is NavPhase.FAILED
    assert nav.store.get(1429) is None
    assert "calibration of map 1429 failed" in caplog.text
    assert sum(1 for a in sim.actions if a.key in ("a", "d")) >= 2  # turned between attempts


def test_partly_blocked_move_does_not_inflate_the_scale() -> None:
    clock = Clock()
    # A wall 10 yd north: the first move (north) stops there, the second (turned) is free.
    sim = SimPlayer(facing=0.0, report_facing=False, blocked=lambda old, new: new[1] < 990.0)
    nav = nav_for(sim, clock, goal_yd=(900.0, 1100.0), scale=None)
    run(nav, sim, clock, 15, until=lambda: nav.store.get(1429) is not None)
    assert nav.store.get(1429).width_yd == pytest.approx(3000, rel=0.03)


# -- stuck ------------------------------------------------------------------------------



def test_stuck_on_a_wall_gives_up(caplog) -> None:
    clock = Clock()
    sim = SimPlayer(facing=0.0, blocked=lambda old, new: new[1] < 950.0)
    nav = nav_for(sim, clock, goal_yd=(1000.0, 850.0))
    run(nav, sim, clock, 90, until=lambda: nav.phase is NavPhase.FAILED)
    assert nav.phase is NavPhase.FAILED
    keys = [a.key for a in sim.actions]
    assert "space" in keys and "s" in keys  # jump, then back off and turn
    assert "recovery steps did not help" in caplog.text
    run(nav, sim, clock, 1.5)
    assert not sim.down("w", clock.now)


def test_jump_frees_a_low_obstacle() -> None:
    clock = Clock()
    low_wall = lambda old, new: new[1] < 950.0 <= old[1]
    sim = SimPlayer(facing=0.0, blocked=low_wall, jumpable=low_wall)
    nav = nav_for(sim, clock, goal_yd=(1000.0, 900.0))
    run(nav, sim, clock, 60, until=lambda: nav.phase in (NavPhase.ARRIVED, NavPhase.FAILED))
    assert nav.phase is NavPhase.ARRIVED
    assert any(a.key == "space" for a in sim.actions)


def test_strafe_used_when_keys_set() -> None:
    clock = Clock()
    sim = SimPlayer(facing=0.0, blocked=lambda old, new: new[1] < 950.0)
    cfg = settings({"goto": [1429, *sim.map_xy(1000.0, 850.0)]},
                   movement={"strafe_left": "q", "strafe_right": "e"})
    nav = Navigator(cfg, clock=clock, store=MapScaleStore(None, {1429: TRUE}))
    run(nav, sim, clock, 90, until=lambda: nav.phase is NavPhase.FAILED)
    keys = [a.key for a in sim.actions]
    assert keys.index("space") < keys.index("q") < keys.index("e") < keys.index("s")


# -- routes ---------------------------------------------------------------------------------


def test_recorder_spacing_and_map_change() -> None:
    rec = RouteRecorder("path", 10.0, lambda m: TRUE)
    for i in range(401):  # 200 yd east in 0.5 yd steps
        rec.add(1429, (1000 + i * 0.5) / 3000, 0.5)
    assert 20 <= len(rec.route.waypoints) <= 21  # about every 10 yd (float steps)
    assert rec.add(1453, 0.1, 0.1)  # walked into a city: always a waypoint
    assert not rec.add(None, None, None)


def test_route_file_round_trip(tmp_path: Path) -> None:
    route = Route("loop-1", True, [MapPoint(1429, 0.1, 0.2), MapPoint(1429, 0.3, 0.4)])
    save_route(tmp_path, route)
    assert load_route(tmp_path, "loop-1") == route
    with pytest.raises(ValueError):
        save_route(tmp_path, Route("../evil", False, route.waypoints))


def test_follower_wraps_finishes_and_resumes() -> None:
    pts = [MapPoint(1, i / 100, 0.5) for i in range(10)]
    loop = RouteFollower(Route("l", True, pts), lookahead=3)
    for _ in range(10):
        loop.arrived()
    assert loop.index == 0 and not loop.finished
    one_way = RouteFollower(Route("o", False, pts[:2]), lookahead=3)
    one_way.arrived()
    assert one_way.is_last
    one_way.arrived()
    assert one_way.finished
    # Resume: nearest of the next 3 only, never a shortcut to waypoint 8.
    loop.index = 2
    loop.resume(1, (0.081, 0.5), MapScale(100, 100))
    assert loop.index == 4


def test_follower_map_change() -> None:
    pts = [MapPoint(1, 0.1, 0.1), MapPoint(1, 0.2, 0.1), MapPoint(2, 0.5, 0.5), MapPoint(2, 0.6, 0.5)]
    f = RouteFollower(Route("cave", False, pts), lookahead=5)
    f.match_map(2)
    assert f.index == 2 and not f.lost
    f.match_map(3)
    assert f.lost


def test_follow_looped_square_route() -> None:
    clock = Clock()
    sim = SimPlayer(facing=2.0)
    corners = [(1000.0, 1000.0), (1060.0, 1000.0), (1060.0, 940.0), (1000.0, 940.0)]
    route = Route("square", True, [MapPoint(1429, *sim.map_xy(e, s)) for e, s in corners])
    nav = nav_for(sim, clock, route=route)
    visited: list[int] = []

    def lap() -> bool:
        i = nav.follower.index
        if not visited or visited[-1] != i:
            visited.append(i)
        return len(visited) >= 6

    run(nav, sim, clock, 120, until=lap)
    assert visited[:6] in ([0, 1, 2, 3, 0, 1], [1, 2, 3, 0, 1, 2])
    assert nav.phase is NavPhase.TRAVEL


def test_one_way_route_arrives_at_the_end() -> None:
    clock = Clock()
    sim = SimPlayer(facing=0.0)
    pts = [(1000.0, 980.0), (1000.0, 960.0), (1020.0, 940.0)]
    route = Route("road", False, [MapPoint(1429, *sim.map_xy(e, s)) for e, s in pts])
    nav = nav_for(sim, clock, route=route)
    run(nav, sim, clock, 40, until=lambda: nav.phase is NavPhase.ARRIVED)
    assert nav.phase is NavPhase.ARRIVED
    assert sim.dist_to(1020.0, 940.0) <= 3.5
    # Intermediate waypoints are passed without stopping: one stop, at the end.
    assert [a.hold_ms for a in sim.actions if a.key == "w"].count(0) == 1


# -- tools ------------------------------------------------------------------------------------


def _tool(name: str):
    import importlib.util

    path = Path(__file__).resolve().parents[1] / "tools" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"tool_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_map_scale_tool(tmp_path: Path, capsys) -> None:
    scales = tmp_path / "scales.json"
    conf = tmp_path / "settings.yaml"
    conf.write_text(f"nav:\n  scale_file: {scales.as_posix()}\n", encoding="utf-8")
    tool = _tool("map_scale")
    assert tool.main(["--config", str(conf), "set", "1429", "3000"]) == 0
    assert MapScaleStore(scales).get(1429) == MapScale(3000, 2000, "set")
    assert tool.main(["--config", str(conf), "list"]) == 0
    assert "map 1429: 3000 x 2000 yd (set)" in capsys.readouterr().out
    assert tool.main(["--config", str(conf), "forget", "1429"]) == 0
    assert tool.main(["--config", str(conf), "forget", "1429"]) == 1


def test_record_route_tool_rejects_bad_names(tmp_path: Path) -> None:
    conf = tmp_path / "settings.yaml"
    conf.write_text("{}\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        _tool("record_route").main(["--config", str(conf), "--name", "../x"])


# -- brain: travel and combat ------------------------------------------------------------


def make_brain(sim: SimPlayer, clock: Clock, combat: bool = True, route: Route | None = None,
               goal_yd=None):
    from wowbot.brain.fsm import Brain

    nav = {}
    if goal_yd is not None:
        nav["goto"] = [sim.map_id, *sim.map_xy(*goal_yd)]
    cfg = settings(nav, combat={"enabled": combat})
    return Brain(cfg, clock=clock, nav_store=MapScaleStore(None, {sim.map_id: TRUE}), nav_route=route)



def plates():
    from wowbot.perception.types import Target

    return [Target(bbox=(10, 10, 50, 12), reaction="hostile")]


def test_travel_does_not_pick_fights() -> None:
    clock = Clock()
    sim = SimPlayer(facing=0.0)
    brain = make_brain(sim, clock, goal_yd=(1000.0, 900.0))
    run(brain, sim, clock, 5, targets=plates())
    keys = [a.key for a in sim.actions]
    assert "w" in keys and "tab" not in keys
    assert brain.state.value == "travel"


def test_attacked_on_the_road_stops_fights_and_resumes() -> None:
    clock = Clock()
    sim = SimPlayer(facing=0.0)
    brain = make_brain(sim, clock, goal_yd=(1000.0, 850.0))
    run(brain, sim, clock, 3)
    assert sim.down("w", clock.now)
    sim.in_combat = True
    n = len(sim.actions)
    run(brain, sim, clock, 0.05, targets=plates())
    assert sim.actions[n].key == "w" and sim.actions[n].hold_ms == 0  # forward released first
    run(brain, sim, clock, 3, targets=plates())
    assert not sim.down("w", clock.now)
    assert "tab" in [a.key for a in sim.actions[n:]]  # fights back
    assert not any(a.key == "w" and a.hold_ms > 0 for a in sim.actions[n:])
    sim.in_combat = False
    run(brain, sim, clock, 40, until=lambda: brain.nav.phase is NavPhase.ARRIVED)
    assert brain.nav.phase is NavPhase.ARRIVED and sim.dist_to(1000.0, 850.0) <= 3.5


def test_grind_route_tabs_for_targets_while_walking() -> None:
    clock = Clock()
    sim = SimPlayer(facing=0.0)
    corners = [(1000.0, 1000.0), (1040.0, 1000.0), (1040.0, 960.0)]
    route = Route("grind", True, [MapPoint(1429, *sim.map_xy(e, s)) for e, s in corners])
    brain = make_brain(sim, clock, route=route)
    run(brain, sim, clock, 6, targets=plates())
    keys = [a.key for a in sim.actions]
    assert "tab" in keys and "w" in keys


def test_after_arrival_the_combat_loop_looks_for_targets() -> None:
    clock = Clock()
    sim = SimPlayer(facing=0.0)
    brain = make_brain(sim, clock, goal_yd=(1000.0, 990.0))
    run(brain, sim, clock, 10, until=lambda: brain.nav.done)
    run(brain, sim, clock, 3, targets=plates())
    assert "tab" in [a.key for a in sim.actions]
    assert brain.state.value == "acquire"


def test_nav_without_combat_stands_still_in_combat() -> None:
    clock = Clock()
    sim = SimPlayer(facing=0.0)
    brain = make_brain(sim, clock, combat=False, goal_yd=(1000.0, 850.0))
    run(brain, sim, clock, 2)
    sim.in_combat = True
    run(brain, sim, clock, 2, targets=plates())
    assert not sim.down("w", clock.now)
    assert brain.state.value == "idle"
    assert "tab" not in [a.key for a in sim.actions]


def test_nav_needs_the_bridge() -> None:
    with pytest.raises(ValueError, match="nav.enabled needs bridge.enabled"):
        Settings.model_validate({"nav": {"enabled": True}})
    with pytest.raises(ValueError, match="exclusive"):
        Settings.model_validate({"bridge": {"enabled": True},
                                 "nav": {"route": "a", "goto": [1, 0.5, 0.5]}})


# -- recording and replay ------------------------------------------------------------------


def test_travel_session_replays_with_its_own_scales(tmp_path: Path) -> None:
    import numpy as np

    from wowbot.brain.fsm import Brain
    from wowbot.brain.state import GameState
    from wowbot.perception.bridge import BridgeReading
    from wowbot.telemetry.recorder import Recorder, player_from_dict
    from wowbot.telemetry.replay import replay_session, session_settings

    scales = tmp_path / "scales.json"
    MapScaleStore(scales).put(1429, TRUE)
    clock = Clock()
    sim = SimPlayer(facing=1.0)
    cfg = Settings.model_validate({
        "bridge": {"enabled": True},
        "telemetry": {"dir": str(tmp_path / "tel"), "frame_hz": 0.001},
        "nav": {"enabled": True, "scale_file": str(scales),
                "goto": [1429, *sim.map_xy(1060.0, 950.0)]},
    })
    brain = Brain(cfg, clock=clock)
    rec = Recorder(cfg, writer=lambda *a: 1, session_name="trip", nav=brain.nav.snapshot()).start()
    frame = np.zeros((4, 4, 3), np.uint8)
    for _ in range(400):
        p = sim.player()
        action = brain.tick(GameState(timestamp=clock.now, player=p))
        rec.record(ts=clock.now, clock=clock.now, frame=frame, targets=[],
                   reading=BridgeReading("ok", player=p), state=brain.state.value, action=action)
        if action is not None:
            sim.apply(action, clock.now)
        sim.advance(clock.now, clock.now + 0.05)
        clock.now += 0.05
    rec.close()
    assert brain.nav.phase is NavPhase.ARRIVED
    scales.unlink()  # the live cache changed since: the replay must not care, nor write it
    result = replay_session(rec.dir, session_settings(rec.dir), tolerance=0.0)
    assert result.same and len(result.recorded) > 5
    assert not scales.exists()
    # Sessions from before record v4 have no map_id.
    old = {k: v for k, v in json.loads(json.dumps(
        __import__("dataclasses").asdict(sim.player()))).items() if k != "map_id"}
    assert player_from_dict({**old, "zone_id": 0}).map_id is None
