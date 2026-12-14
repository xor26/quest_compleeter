"""Safety gates: dry-run, pause, stop, runtime cap and anomaly stops.

``Safety`` is the single authority on whether input may be sent. It is shared
by the loop thread, the input controller's release thread and the global
hotkey listener thread, so every state change happens under one lock and
listeners (the input controller's ``release_all``) are told immediately,
without waiting for the next loop tick.

Live mode starts *paused*: the operator arms input by pressing the pause
hotkey once, after reading the limits the loop prints at start-up.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import Callable

from ..config import SafetyConfig

log = logging.getLogger(__name__)

_ACTION_WINDOW_S = 60.0


class Safety:
    def __init__(
        self,
        cfg: SafetyConfig,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.cfg = cfg
        self._clock = clock
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._stop_reason: str | None = None
        # Live input is never on at start: the operator arms it explicitly.
        self._paused = not cfg.dry_run
        self._started_at = clock()
        self._last_frame_at = self._started_at
        self._actions: deque[float] = deque()
        self._listeners: list[Callable[[], None]] = []

    # -- state ---------------------------------------------------------------

    @property
    def live(self) -> bool:
        return not self.cfg.dry_run

    @property
    def paused(self) -> bool:
        return self._paused

    @property
    def stop_requested(self) -> bool:
        return self._stop.is_set()

    @property
    def stop_reason(self) -> str | None:
        return self._stop_reason

    def allows_input(self) -> bool:
        """True only when live, armed (not paused) and no stop was requested."""
        return self.live and not self._paused and not self._stop.is_set()

    def mode(self) -> str:
        """``DRY-RUN`` | ``PAUSED`` | ``LIVE`` | ``STOPPED`` for the HUD."""
        if self._stop.is_set():
            return "STOPPED"
        if not self.live:
            return "DRY-RUN"
        return "PAUSED" if self._paused else "LIVE"

    def remaining_s(self) -> float:
        return max(0.0, self.cfg.max_runtime_min * 60.0 - (self._clock() - self._started_at))

    # -- listeners -----------------------------------------------------------

    def on_suppress(self, callback: Callable[[], None]) -> None:
        """Call ``callback`` whenever input becomes suppressed (pause or stop)."""
        self._listeners.append(callback)

    def _notify(self) -> None:
        for callback in list(self._listeners):
            try:
                callback()
            except Exception:  # a listener must never block a stop
                log.exception("safety listener failed")

    # -- transitions ---------------------------------------------------------

    def request_stop(self, reason: str = "stop requested") -> None:
        with self._lock:
            if self._stop.is_set():
                return
            self._stop_reason = reason
            self._stop.set()
        log.warning("STOP: %s", reason)
        self._notify()

    def toggle_pause(self) -> None:
        if not self.live:
            log.info("pause hotkey ignored: dry-run, no input is sent anyway")
            return
        with self._lock:
            if self._stop.is_set():
                return
            self._paused = not self._paused
            paused = self._paused
        log.warning("input %s", "PAUSED" if paused else "ARMED (live)")
        if paused:
            self._notify()

    def start(self) -> None:
        """(Re)start the runtime and stale-capture clocks, once capture runs."""
        now = self._clock()
        self._started_at = now
        self._last_frame_at = now

    def refuse_live(self, reason: str) -> None:
        """Drop to dry-run for the rest of the session: input can never be armed."""
        with self._lock:
            was_live = not self.cfg.dry_run
            self.cfg.dry_run = True
            self._paused = False
        if was_live:
            log.error("live input refused: %s; running as dry-run", reason)
            self._notify()

    def pause(self, reason: str) -> None:
        """Suppress input without stopping (e.g. arming is not possible)."""
        with self._lock:
            already = self._paused
            self._paused = True
        if not already:
            log.warning("input PAUSED: %s", reason)
            self._notify()

    # -- per-tick checks -----------------------------------------------------

    def note_frame(self) -> None:
        """The capture delivered a new frame."""
        self._last_frame_at = self._clock()

    def record_action(self) -> None:
        """A keypress was actually sent; stop on a runaway action rate."""
        now = self._clock()
        with self._lock:
            self._actions.append(now)
            while self._actions and now - self._actions[0] > _ACTION_WINDOW_S:
                self._actions.popleft()
            count = len(self._actions)
        if count > self.cfg.max_actions_per_min:
            self.request_stop(
                f"action rate limit: {count} actions in 60 s "
                f"> safety.max_actions_per_min={self.cfg.max_actions_per_min}"
            )

    def check(self) -> bool:
        """Enforce the runtime cap and the stale-capture stop. False = stop."""
        now = self._clock()
        if now - self._started_at >= self.cfg.max_runtime_min * 60.0:
            self.request_stop(
                f"runtime cap reached: safety.max_runtime_min={self.cfg.max_runtime_min:g}"
            )
        elif self.live and now - self._last_frame_at > self.cfg.stale_capture_s:
            # Dry-run keeps waiting (the preview tells the operator what is
            # wrong); live input must never act on a frozen picture.
            self.request_stop(
                f"stale capture: no new frame for {now - self._last_frame_at:.1f} s "
                f"> safety.stale_capture_s={self.cfg.stale_capture_s:g}"
            )
        return not self._stop.is_set()

    def describe_limits(self) -> str:
        c = self.cfg
        return (
            f"kill={c.kill_hotkey} pause={c.pause_hotkey} "
            f"max_runtime={c.max_runtime_min:g} min "
            f"max_actions={c.max_actions_per_min}/min stale_capture={c.stale_capture_s:g} s"
        )
