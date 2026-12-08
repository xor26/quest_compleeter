"""Thin ``pydirectinput`` wrapper.

Uses SendInput with scan codes (the right choice for games), holds keys for a
humanized duration, and refuses to act unless the game window is foreground.
"""

from __future__ import annotations

import logging
import time

from ..capture.calibration import find_window, is_foreground
from ..config import ControlConfig
from . import humanize
from .safety import Safety

log = logging.getLogger(__name__)


class InputController:
    def __init__(
        self,
        cfg: ControlConfig,
        safety: Safety,
        window_title: str | None = None,
        require_foreground: bool = True,
    ) -> None:
        self.cfg = cfg
        self.safety = safety
        self.window_title = window_title
        self.require_foreground = require_foreground
        self._pdi = None

    def _backend(self):
        if self._pdi is None:
            import pydirectinput

            pydirectinput.PAUSE = 0
            pydirectinput.FAILSAFE = False
            self._pdi = pydirectinput
        return self._pdi

    def _foreground_ok(self) -> bool:
        if not self.require_foreground or not self.window_title:
            return True
        hwnd = find_window(self.window_title)
        return hwnd is not None and is_foreground(hwnd)

    def perform(self, action) -> None:
        if not self.safety.allows_input():
            log.debug("suppressed %r (%s)", action.key, action.reason)
            return
        if not self._foreground_ok():
            log.warning("game window not foreground; skipping %r", action.key)
            return

        pdi = self._backend()
        hold = humanize.hold_ms(self.cfg.key_hold_ms[0], self.cfg.key_hold_ms[1],
                                self.cfg.jitter_sigma)
        pdi.keyDown(action.key)
        time.sleep(hold / 1000.0)
        pdi.keyUp(action.key)
