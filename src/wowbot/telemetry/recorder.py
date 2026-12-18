"""Session recorder: frames plus one decision record per loop tick, for offline replay.

A session is a folder ``<telemetry.dir>/<YYYYmmdd-HHMMSS>/``:

- ``session.json``: start time, saved-frame scale, GCD-pad seed, the settings used.
- ``frames/<tick>.jpg``: downscaled frames, ``telemetry.frame_hz`` per second
  plus every tick with an action.
- ``decisions.jsonl``: one line per tick (see ``Recorder.record``).
- ``summary.json``: written on close (ticks, frames written/dropped/capped, size).

The loop thread only builds a small dict and queues it with a reference to the
frame; scaling, JPEG encoding and writing happen on one worker thread. When
the writer falls behind, frames are dropped and counted, never waited for.
See openspec change add-session-recorder.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, fields
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from ..config import Settings
from ..perception.bridge import BridgeReading, PlayerState, SpellState, TargetState
from ..perception.types import Target

log = logging.getLogger(__name__)

FrameWriter = Callable[[Path, np.ndarray, float, int], int]
_STOP = object()
_FLUSH_S = 1.0


def write_jpeg(path: Path, image: np.ndarray, scale: float, quality: int) -> int:
    """Scale and encode ``image`` to ``path``; returns the bytes written."""
    import cv2  # lazy

    if scale != 1.0:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError("JPEG encoding failed")
    path.write_bytes(buf.tobytes())
    return len(buf)


# -- (de)serialisation of the bridge reading -----------------------------------------


def player_to_dict(p: PlayerState) -> dict[str, Any]:
    return asdict(p)


def player_from_dict(d: dict[str, Any]) -> PlayerState:
    # Keys PlayerState no longer has (``client`` in older sessions) are dropped.
    known = {f.name for f in fields(PlayerState)}
    d = {k: v for k, v in d.items() if k in known}
    # Sessions from before record v4 have zone_id (never a real id), no map_id.
    d.setdefault("map_id", None)
    if d.get("target") is not None:
        d["target"] = TargetState(**d["target"])
    d["spells"] = tuple(SpellState(**s) for s in d.get("spells") or ())
    return PlayerState(**d)


def reading_to_dict(r: BridgeReading | None) -> dict[str, Any] | None:
    if r is None:
        return None
    return {
        "status": r.status,
        "detail": r.detail,
        "online": r.online,
        "player": player_to_dict(r.player) if r.player is not None else None,
    }


def target_to_dict(t: Target) -> dict[str, Any]:
    return {
        "bbox": list(t.bbox),
        "confidence": round(float(t.confidence), 4),
        "reaction": t.reaction,
        "name": t.name,
        "level": t.level,
        "track_id": t.track_id,
    }


def target_from_dict(d: dict[str, Any], timestamp: float = 0.0) -> Target:
    return Target(
        bbox=tuple(d["bbox"]),
        confidence=d.get("confidence", 1.0),
        reaction=d.get("reaction", "unknown"),
        name=d.get("name"),
        level=d.get("level"),
        track_id=d.get("track_id"),
        timestamp=timestamp,
    )


# -- recorder ------------------------------------------------------------------------


class Recorder:
    def __init__(
        self,
        settings: Settings,
        *,
        writer: FrameWriter = write_jpeg,
        session_name: str | None = None,
        seed: int | None = None,
        nav: dict[str, Any] | None = None,
    ) -> None:
        self.settings = settings
        self.seed = seed  # the brain's GCD-pad seed, for replay
        self.nav = nav  # map scales and route at the start (Navigator.snapshot), for replay
        self.cfg = settings.telemetry
        self._writer = writer
        name = session_name or datetime.now().strftime("%Y%m%d-%H%M%S")
        root = Path(self.cfg.dir)
        path = root / name
        n = 1
        while path.exists():
            n += 1
            path = root / f"{name}-{n}"
        self.dir = path
        self._queue: queue.Queue = queue.Queue(maxsize=4096)
        self._pending = threading.Semaphore(self.cfg.max_pending_frames)
        self._thread: threading.Thread | None = None
        self._cap_bytes = int(self.cfg.max_session_mb * 1024 * 1024)
        self._last_frame_at: float | None = None
        # Loop-thread counters.
        self.ticks = 0
        self.frames_dropped = 0
        self.decisions_dropped = 0
        # Worker-thread counters.
        self.frames_written = 0
        self.frames_capped = 0
        self.frame_errors = 0
        self.frame_bytes = 0
        self.cap_reached = False
        self.started = time.time()

    # -- lifecycle -------------------------------------------------------------------

    def start(self) -> Recorder:
        (self.dir / "frames").mkdir(parents=True, exist_ok=True)
        info = {
            "started": datetime.now().isoformat(timespec="seconds"),
            "scale": self.cfg.scale,
            "seed": self.seed,
            "nav": self.nav,
            "settings": self.settings.model_dump(mode="json"),
        }
        (self.dir / "session.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
        self._thread = threading.Thread(target=self._run, name="recorder", daemon=True)
        self._thread.start()
        log.info("recording session to %s", self.dir)
        return self

    def close(self, timeout: float = 10.0) -> dict[str, Any]:
        """Finish writing, write ``summary.json`` and return the summary."""
        if self._thread is not None:
            self._queue.put(_STOP)  # blocking: the worker drains the queue
            self._thread.join(timeout=timeout)
            if self._thread.is_alive():
                log.warning("recorder: writer still busy after %.0f s; summary may be short", timeout)
            self._thread = None
        summary = self.summary()
        if self.dir.exists():
            (self.dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        log.info(
            "recorded %d ticks, %d frames (%.1f MB), %d frames dropped, %d over the cap -> %s",
            summary["ticks"], summary["frames_written"], summary["frame_mb"],
            summary["frames_dropped"], summary["frames_capped"], self.dir,
        )
        return summary

    def summary(self) -> dict[str, Any]:
        return {
            "ticks": self.ticks,
            "duration_s": round(time.time() - self.started, 1),
            "frames_written": self.frames_written,
            "frames_dropped": self.frames_dropped,
            "frames_capped": self.frames_capped,
            "frame_errors": self.frame_errors,
            "decisions_dropped": self.decisions_dropped,
            "frame_mb": round(self.frame_bytes / (1024 * 1024), 2),
            "cap_reached": self.cap_reached,
        }

    # -- loop thread -----------------------------------------------------------------

    def record(
        self,
        *,
        ts: float,
        clock: float,
        frame: np.ndarray | None,
        targets: Sequence[Target],
        reading: BridgeReading | None,
        state: str,
        action: Any = None,
        stages: dict[str, float] | None = None,
    ) -> None:
        """Queue one tick. Never blocks.

        ``ts`` is the capture time, ``clock`` the ``perf_counter`` reading just
        before the brain ran (replay drives the brain's clock with it).
        """
        tick = self.ticks
        self.ticks += 1
        rec: dict[str, Any] = {
            "tick": tick,
            "ts": ts,
            "clock": clock,
            "frame": None,
            "targets": [target_to_dict(t) for t in targets],
            "bridge": reading_to_dict(reading),
            "frame_width": int(frame.shape[1]) if frame is not None else None,
            "state": state,
            "action": (
                {"key": action.key, "reason": action.reason, "hold_ms": action.hold_ms,
                 "move": bool(getattr(action, "move", False))}
                if action is not None else None
            ),
            "stages": {k: round(v, 3) for k, v in (stages or {}).items()},
        }
        image = None
        due = action is not None or self._last_frame_at is None or (
            clock - self._last_frame_at >= 1.0 / self.cfg.frame_hz
        )
        if frame is not None and due:
            if self.cap_reached:
                self.frames_capped += 1
            elif self._pending.acquire(blocking=False):
                image = frame
                rec["frame"] = f"frames/{tick:06d}.jpg"
                self._last_frame_at = clock
            else:
                self.frames_dropped += 1
        try:
            self._queue.put_nowait((rec, image))
        except queue.Full:
            self.decisions_dropped += 1
            if image is not None:
                self.frames_dropped += 1
                self._pending.release()

    # -- worker thread ---------------------------------------------------------------

    def _run(self) -> None:
        last_flush = time.perf_counter()
        with (self.dir / "decisions.jsonl").open("a", encoding="utf-8") as out:
            while True:
                item = self._queue.get()
                if item is _STOP:
                    break
                rec, image = item
                if image is not None:
                    self._write_frame(rec, image)
                out.write(json.dumps(rec, separators=(",", ":")) + "\n")
                now = time.perf_counter()
                if self._queue.empty() or now - last_flush >= _FLUSH_S:
                    out.flush()
                    last_flush = now

    def _write_frame(self, rec: dict[str, Any], image: np.ndarray) -> None:
        try:
            if self.frame_bytes >= self._cap_bytes:
                self.cap_reached = True
                self.frames_capped += 1
                rec["frame"] = None
                return
            self.frame_bytes += self._writer(
                self.dir / rec["frame"], image, self.cfg.scale, self.cfg.jpeg_quality
            )
            self.frames_written += 1
            if self.frame_bytes >= self._cap_bytes and not self.cap_reached:
                self.cap_reached = True
                log.warning("recorder: session reached %.0f MB; frames stop, decisions continue",
                            self.cfg.max_session_mb)
        except Exception:  # a bad frame must not stop the recording
            log.exception("recorder: writing %s failed", rec["frame"])
            self.frame_errors += 1
            rec["frame"] = None
        finally:
            self._pending.release()
