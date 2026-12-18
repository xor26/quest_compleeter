"""Thin ``pydirectinput`` wrapper with non-blocking holds.

Uses SendInput with scan codes (the right choice for games) and refuses to act
unless input is armed and the game window is foreground.

A press is ``keyDown`` now plus a ``keyUp`` scheduled on a release thread, so
the loop never sleeps through a hold (combat and navigation need holds of
hundreds of ms). Every key that is down is tracked; ``release_all`` lifts them
all and is called on pause, on stop (from any thread, including the kill
hotkey) and from the loop's ``finally``.
"""

from __future__ import annotations

import heapq
import logging
import random
import threading
import time
from collections.abc import Callable

from ..capture.calibration import find_window, is_foreground
from ..config import ControlConfig
from . import humanize
from .safety import Safety

log = logging.getLogger(__name__)


def _load_pydirectinput():
    import pydirectinput

    pydirectinput.PAUSE = 0
    pydirectinput.FAILSAFE = False
    return pydirectinput


class InputController:
    def __init__(
        self,
        cfg: ControlConfig,
        safety: Safety,
        window_title: str | None = None,
        require_foreground: bool = True,
        backend_factory: Callable[[], object] = _load_pydirectinput,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.cfg = cfg
        self.safety = safety
        self.window_title = window_title
        self.require_foreground = require_foreground
        self._backend_factory = backend_factory
        self._clock = clock
        self._backend_obj = None
        self._lock = threading.Condition()
        self._held: dict[str, float] = {}  # key -> release deadline
        self._deadlines: list[tuple[float, str]] = []  # heap, may hold stale entries
        self._closed = False
        self._thread: threading.Thread | None = None
        safety.on_suppress(self.release_all)

    # -- backend ---------------------------------------------------------------

    def _backend(self):
        if self._backend_obj is None:
            self._backend_obj = self._backend_factory()
        return self._backend_obj

    def _foreground_ok(self) -> bool:
        if not self.require_foreground or not self.window_title:
            return True
        hwnd = find_window(self.window_title)
        return hwnd is not None and is_foreground(hwnd)

    # -- public API ------------------------------------------------------------

    @property
    def held_keys(self) -> set[str]:
        with self._lock:
            return set(self._held)

    def perform(self, action) -> bool:
        """Tap ``action.key`` for a humanized duration, or hold a movement key for
        ``action.hold_ms`` (within 5 %). True if it was sent."""
        if getattr(action, "move", False):
            hold = action.hold_ms * (0.95 + random.random() * 0.1)
        else:
            hold = humanize.hold_ms(self.cfg.key_hold_ms[0], self.cfg.key_hold_ms[1],
                                    self.cfg.jitter_sigma)
        return self.hold(action.key, hold, reason=getattr(action, "reason", ""),
                         extend=getattr(action, "move", False))

    def hold(self, key: str, duration_ms: float, reason: str = "", extend: bool = False) -> bool:
        """Press ``key`` now and release it ``duration_ms`` later, without blocking.

        ``extend`` (movement holds): if ``key`` is already down, move its release
        to ``duration_ms`` from now instead of skipping, so 0 releases it at once.
        That sends no key event and does not count as an action. A 0 ms hold of a
        key that is not down does nothing.
        """
        if not self.safety.allows_input():
            log.debug("suppressed %r (%s)", key, reason)
            return False
        if not self._foreground_ok():
            log.warning("game window not foreground; skipping %r", key)
            self.release_all()
            return False
        with self._lock:
            if self._closed:
                return False
            if key in self._held:
                if not extend:
                    log.debug("%r already held; press skipped", key)
                    return False
                deadline = self._clock() + duration_ms / 1000.0
                self._held[key] = deadline
                heapq.heappush(self._deadlines, (deadline, key))
                self._lock.notify()
                return True
            if extend and duration_ms <= 0:
                return False
            # Re-check under the lock: a kill on another thread between the
            # first check and here must win.
            if not self.safety.allows_input():
                return False
            self._backend().keyDown(key)
            deadline = self._clock() + duration_ms / 1000.0
            self._held[key] = deadline
            heapq.heappush(self._deadlines, (deadline, key))
            self._ensure_thread()
            self._lock.notify()
        self.safety.record_action()
        return True

    def release_all(self) -> None:
        """Release every key this controller pressed and has not released yet."""
        with self._lock:
            keys = list(self._held)
            self._held.clear()
            self._deadlines.clear()
            self._lock.notify()
            for key in keys:
                self._key_up(key)
        if keys:
            log.info("released held keys: %s", ", ".join(keys))

    def close(self) -> None:
        """Release everything and stop the release thread."""
        self.release_all()
        with self._lock:
            self._closed = True
            self._lock.notify()
        if self._thread is not None:
            self._thread.join(timeout=1.0)

    # -- release thread --------------------------------------------------------

    def _key_up(self, key: str) -> None:
        try:
            self._backend().keyUp(key)
        except Exception:  # keep releasing the other keys
            log.exception("keyUp(%r) failed", key)

    def _ensure_thread(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(
                target=self._release_loop, name="input-release", daemon=True
            )
            self._thread.start()

    def _release_loop(self) -> None:
        with self._lock:
            while not self._closed:
                if not self._deadlines:
                    self._lock.wait()
                    continue
                deadline, key = self._deadlines[0]
                wait = deadline - self._clock()
                if wait > 0:
                    self._lock.wait(timeout=wait)
                    continue
                heapq.heappop(self._deadlines)
                if self._held.get(key) == deadline:
                    del self._held[key]
                    self._key_up(key)
