"""Safety gates: dry-run, stop flag, runtime cap.

The kill hotkey is reserved but not yet wired to a global listener; until then,
Ctrl+C in the terminal is the panic stop.
"""

from __future__ import annotations

import threading

from ..config import SafetyConfig


class Safety:
    def __init__(self, cfg: SafetyConfig) -> None:
        self.cfg = cfg
        self._stop = threading.Event()

    @property
    def stop_requested(self) -> bool:
        return self._stop.is_set()

    def request_stop(self) -> None:
        self._stop.set()

    def allows_input(self) -> bool:
        """False while in dry-run or after a stop was requested."""
        return (not self.cfg.dry_run) and not self._stop.is_set()
