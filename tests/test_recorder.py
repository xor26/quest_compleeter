"""Session recorder and session replay (openspec change add-session-recorder)."""

from __future__ import annotations

import json
import random
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from wowbot.brain.fsm import Brain
from wowbot.brain.policy import Action
from wowbot.brain.state import GameState
from wowbot.config import Settings
from wowbot.perception.bridge import BridgeReading, PlayerState, SpellState, TargetState
from wowbot.perception.types import Target
from wowbot.telemetry.recorder import Recorder, player_from_dict, player_to_dict
from wowbot.telemetry.replay import Press, diff_actions, format_result, replay_session

ROOT = Path(__file__).resolve().parent.parent
FRAME = np.zeros((40, 80, 3), dtype=np.uint8)
PLATE = Target(bbox=(10, 10, 50, 12), reaction="hostile", name="Boar", level=5)

MOB = TargetState(
    dead=False, tapped_by_other=False, is_player=False, reaction=2,
    hp_pct=100.0, level=10, classification="normal",
)


def player(**kw) -> PlayerState:
    base = PlayerState(
        counter=0, hp_pct=100.0, level=10, in_combat=False, dead=False,
        ghost=False, power_pct=100, power_type="mana", casting=False, channeling=False,
        target=None, target_available=True, in_range=None, gcd_s=None,
        spells=(SpellState(name="Maul", cooldown_s=0.0, usable=True),),
        map_x=0.5, map_y=0.25, zone_id=3, facing=1.0, ui_error=None, ui_error_seq=0,
        free_bag_slots=None, mana_pct=100.0, form="caster",
    )
    return replace(base, **kw)


def reading(p: PlayerState | None) -> BridgeReading:
    if p is None:
        return BridgeReading(status="missing")
    return BridgeReading(status="ok", player=p, online=True)


def settings(tmp_path: Path, combat: dict | None = None, **telemetry) -> Settings:
    data = {"telemetry": {"dir": str(tmp_path), **telemetry}}
    if combat is not None:
        data["bridge"] = {"enabled": True}
        data["combat"] = {"enabled": True, **combat}
    return Settings.model_validate(data)


class FakeWriter:
    def __init__(self, size: int = 1000, delay: float = 0.0, fail_on: int | None = None) -> None:
        self.size = size
        self.delay = delay
        self.fail_on = fail_on
        self.calls = 0
        self.gate = threading.Event()
        self.gate.set()

    def __call__(self, path: Path, image: np.ndarray, scale: float, quality: int) -> int:
        self.gate.wait()
        self.calls += 1
        if self.delay:
            time.sleep(self.delay)
        if self.fail_on is not None and self.calls == self.fail_on:
            raise OSError("disk full")
        path.write_bytes(b"x")
        return self.size


def lines(rec: Recorder) -> list[dict]:
    return [json.loads(x) for x in (rec.dir / "decisions.jsonl").read_text().splitlines()]


# -- recorder -------------------------------------------------------------------------


def test_session_folder_and_records(tmp_path: Path) -> None:
    rec = Recorder(settings(tmp_path), writer=FakeWriter(), session_name="s", seed=7).start()
    p = player(target=MOB)
    rec.record(ts=1.0, clock=10.0, frame=FRAME, targets=[PLATE], reading=reading(p),
               state="fight", action=Action("1", 40, "maul"), stages={"infer": 12.3456})
    rec.record(ts=1.1, clock=10.1, frame=FRAME, targets=[], reading=reading(None), state="offline")
    summary = rec.close()

    info = json.loads((tmp_path / "s" / "session.json").read_text())
    assert info["seed"] == 7 and "client" not in info and info["scale"] == 0.5
    assert info["settings"]["telemetry"]["frame_hz"] == 2.0
    first, second = lines(rec)
    assert first["frame"] == "frames/000000.jpg" and (rec.dir / first["frame"]).exists()
    assert first["action"] == {"key": "1", "reason": "maul", "hold_ms": 40, "move": False}
    assert first["frame_width"] == 80
    assert first["targets"][0]["name"] == "Boar" and first["targets"][0]["bbox"] == [10, 10, 50, 12]
    assert first["stages"] == {"infer": 12.346}
    assert player_from_dict(first["bridge"]["player"]) == p
    # Sessions recorded before the modern-only bridge carry a "client" key.
    assert player_from_dict({**first["bridge"]["player"], "client": "modern"}) == p
    # Bridge offline: status kept, no player; no frame (0.1 s after the last, no action).
    assert second["bridge"] == {"status": "missing", "detail": "", "online": False, "player": None}
    assert second["frame"] is None and second["action"] is None
    assert summary["ticks"] == 2 and summary["frames_written"] == 1
    assert json.loads((rec.dir / "summary.json").read_text()) == summary


def test_frames_at_rate_and_on_every_action(tmp_path: Path) -> None:
    rec = Recorder(settings(tmp_path, frame_hz=2), writer=FakeWriter()).start()
    for i in range(20):  # 2 s at 10 Hz; an action on tick 3
        action = Action("1", 40, "maul") if i == 3 else None
        rec.record(ts=i / 10, clock=i / 10, frame=FRAME, targets=[], reading=None,
                   state="fight", action=action)
    rec.close()
    framed = [r["tick"] for r in lines(rec) if r["frame"]]
    assert framed == [0, 3, 8, 13, 18]


def test_slow_disk_drops_frames_never_blocks(tmp_path: Path) -> None:
    writer = FakeWriter(delay=0.05)
    writer.gate.clear()  # the writer is stuck until released
    rec = Recorder(settings(tmp_path, frame_hz=1000, max_pending_frames=4), writer=writer).start()
    t0 = time.perf_counter()
    for i in range(50):
        rec.record(ts=i, clock=i, frame=FRAME, targets=[], reading=None, state="idle")
    assert time.perf_counter() - t0 < 0.2  # the loop never waited for the disk
    writer.gate.set()
    summary = rec.close()
    assert summary["frames_written"] == 4
    assert summary["frames_dropped"] == 46
    records = lines(rec)
    assert len(records) == 50  # every decision is kept
    for r in records:
        assert (r["frame"] is None) or (rec.dir / r["frame"]).exists()


def test_size_cap_stops_frames_keeps_decisions(tmp_path: Path) -> None:
    writer = FakeWriter(size=400 * 1024)
    rec = Recorder(settings(tmp_path, frame_hz=1000, max_session_mb=1), writer=writer).start()
    for i in range(10):
        rec.record(ts=i, clock=i, frame=FRAME, targets=[], reading=None, state="idle")
        time.sleep(0.01)  # let the writer catch up so the cap is seen in order
    summary = rec.close()
    assert summary["cap_reached"] is True
    assert summary["frames_written"] == 3  # 1.2 MB >= 1 MB
    assert summary["frames_capped"] == 7
    records = lines(rec)
    assert len(records) == 10
    assert [bool(r["frame"]) for r in records] == [True] * 3 + [False] * 7


def test_failed_frame_leaves_no_dangling_reference(tmp_path: Path) -> None:
    rec = Recorder(settings(tmp_path, frame_hz=1000), writer=FakeWriter(fail_on=2)).start()
    for i in range(3):
        rec.record(ts=i, clock=i, frame=FRAME, targets=[], reading=None, state="idle")
    summary = rec.close()
    assert summary["frame_errors"] == 1
    assert [r["frame"] is None for r in lines(rec)] == [False, True, False]


def test_session_names_do_not_collide(tmp_path: Path) -> None:
    a = Recorder(settings(tmp_path), writer=FakeWriter(), session_name="x").start()
    b = Recorder(settings(tmp_path), writer=FakeWriter(), session_name="x").start()
    a.close()
    b.close()
    assert a.dir.name == "x" and b.dir.name == "x-2"


def test_real_jpeg_writer(tmp_path: Path) -> None:
    cv2 = pytest.importorskip("cv2")
    rec = Recorder(settings(tmp_path, scale=0.5)).start()
    image = np.full((100, 200, 3), 128, dtype=np.uint8)
    rec.record(ts=0, clock=0, frame=image, targets=[], reading=None, state="idle")
    rec.close()
    saved = cv2.imread(str(rec.dir / "frames" / "000000.jpg"))
    assert saved.shape == (50, 100, 3)
    assert rec.frame_bytes > 0


def test_player_state_round_trip() -> None:
    p = player(target=MOB, form="bear", ui_error="Out of range")
    assert player_from_dict(json.loads(json.dumps(player_to_dict(p)))) == p
    assert player_from_dict(player_to_dict(player())) == player()


# -- replay ---------------------------------------------------------------------------


def fight_script() -> list[tuple[PlayerState | None, list[Target]]]:
    """10 Hz frames: target, bear, fight for 6 s, a bridge drop-out, kill, low HP."""
    frames: list[tuple[PlayerState | None, list[Target]]] = []
    frames += [(player(), [PLATE])] * 3
    frames += [(player(target=MOB), [PLATE])] * 20
    bear = player(target=MOB, form="bear", in_combat=True)
    frames += [(bear, [PLATE])] * 30
    frames += [(None, [PLATE])] * 3
    frames += [(bear, [PLATE])] * 30
    frames += [(replace(bear, target=replace(MOB, dead=True)), [])] * 5
    frames += [(player(form="bear", hp_pct=50.0), [])] * 20
    frames += [(player(form="caster", hp_pct=50.0), [])] * 60
    return frames


def record_session(tmp_path: Path, combat: dict, name: str = "fight") -> Path:
    cfg = settings(tmp_path, combat=combat, frame_hz=2)
    seed = 1234
    now = [100.0]
    brain = Brain(cfg, clock=lambda: now[0], rng=random.Random(seed))
    rec = Recorder(cfg, writer=FakeWriter(), session_name=name, seed=seed).start()
    for i, (p, plates) in enumerate(fight_script()):
        now[0] = 100.0 + i / 10
        gs = GameState(timestamp=now[0], targets=list(plates), player=p)
        action = brain.tick(gs)
        rec.record(ts=now[0], clock=now[0], frame=FRAME, targets=plates, reading=reading(p),
                   state=brain.state.value, action=action)
    rec.close()
    return rec.dir


def test_replay_same_code_same_decisions(tmp_path: Path) -> None:
    session = record_session(tmp_path, combat={})
    from wowbot.telemetry.replay import session_settings

    result = replay_session(session, session_settings(session), tolerance=0.0)
    keys = [p.key for p in result.recorded]
    assert keys[:3] == ["tab", "9", "x"] and "1" in keys and keys[-3:] == ["9", "q", "e"]
    assert result.same, format_result(result)
    assert [(p.tick, p.key) for p in result.replayed] == [(p.tick, p.key) for p in result.recorded]


def test_replay_reports_behaviour_change(tmp_path: Path) -> None:
    session = record_session(tmp_path, combat={})
    changed = settings(tmp_path, combat={"heal_below_hp": 40, "keys": {"maul": "2"}})
    result = replay_session(session, changed)
    assert not result.same
    assert {p.key for p in result.missing} == {"1", "9", "q", "e"}
    assert "2" in {p.key for p in result.extra}
    text = format_result(result)
    assert "replay did not press it" in text and "not in the recording" in text


def test_replay_perception_differences(tmp_path: Path) -> None:
    session = record_session(tmp_path, combat={})
    from wowbot.telemetry.replay import session_settings

    seen_sizes = []

    def perceive(image: np.ndarray, ts: float) -> list[Target]:
        seen_sizes.append(image.shape[:2])
        return []  # the "new detector" misses every plate

    result = replay_session(session, session_settings(session), perceive=perceive,
                            load_frame=lambda path: FRAME[::2, ::2])
    assert seen_sizes and seen_sizes[0] == FRAME.shape[:2]  # scaled back up by 1/scale
    assert result.perception and all(d.recorded_hostile == 1 for d in result.perception)
    assert all(d.replayed_hostile == 0 for d in result.perception)


def test_diff_actions_tolerance() -> None:
    rec = [Press(0, 1.0, "1", ""), Press(10, 2.0, "1", ""), Press(20, 3.0, "x", "")]
    rep = [Press(1, 1.1, "1", ""), Press(12, 2.2, "1", ""), Press(25, 3.5, "x", "")]
    missing, extra = diff_actions(rec, rep, tolerance=0.3)
    assert missing == [rec[2]] and extra == [rep[2]]
    missing, extra = diff_actions(rec, rep, tolerance=0.6)
    assert missing == [] and extra == []
    # One replayed press can't match two recorded ones.
    missing, extra = diff_actions([Press(0, 1.0, "1", ""), Press(1, 1.1, "1", "")],
                                  [Press(0, 1.0, "1", "")], tolerance=0.5)
    assert len(missing) == 1 and extra == []


def test_replay_tool_exit_codes(tmp_path: Path) -> None:
    session = record_session(tmp_path, combat={})
    run = [sys.executable, str(ROOT / "tools" / "replay.py"), "--session", str(session)]
    same = subprocess.run(run, check=False, capture_output=True, text=True, cwd=ROOT, timeout=120)
    assert same.returncode == 0, same.stdout + same.stderr
    assert "no differences" in same.stdout
    cfg = tmp_path / "changed.yaml"
    cfg.write_text("bridge: {enabled: true}\ncombat: {enabled: true, heal_below_hp: 40}\n")
    changed = subprocess.run(run + ["--config", str(cfg)], check=False, capture_output=True, text=True,
                             cwd=ROOT, timeout=120)
    assert changed.returncode == 2, changed.stdout + changed.stderr
    assert "action differences" in changed.stdout
