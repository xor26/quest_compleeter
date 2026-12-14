"""Global kill / pause hotkeys, heard while the game window has focus.

Uses a low-level keyboard hook through ``pynput`` (lazy import). If the
listener cannot start, the failure is logged and Ctrl+C in the terminal stays
the panic stop; live input then cannot be armed (see ``loop.run``).

Windows caveat: a hook in a non-elevated process does not see keys typed into
an elevated (run-as-administrator) game, and SendInput into it is dropped.
``game_is_elevated_over_us`` detects that so live mode can refuse to arm.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from collections.abc import Callable

log = logging.getLogger(__name__)


def _parse_key(name: str, keyboard):
    """Map a config name ("f12", "pause", "x") to a pynput key."""
    name = name.strip().lower()
    if len(name) == 1:
        return keyboard.KeyCode.from_char(name)
    try:
        return keyboard.Key[name]
    except KeyError:
        raise ValueError(f"unknown hotkey name {name!r}") from None


class HotkeyListener:
    def __init__(
        self,
        kill_key: str,
        pause_key: str,
        on_kill: Callable[[], None],
        on_pause: Callable[[], None],
        keyboard_module=None,
    ) -> None:
        self.kill_key = kill_key
        self.pause_key = pause_key
        self.on_kill = on_kill
        self.on_pause = on_pause
        self._keyboard = keyboard_module
        self._listener = None
        self._kill = None
        self._pause = None

    @property
    def running(self) -> bool:
        return self._listener is not None

    def start(self) -> bool:
        """Start listening. False (with a logged reason) if that is not possible."""
        try:
            keyboard = self._keyboard
            if keyboard is None:
                from pynput import keyboard
            self._kill = _parse_key(self.kill_key, keyboard)
            self._pause = _parse_key(self.pause_key, keyboard)
            listener = keyboard.Listener(on_press=self._on_press)
            listener.daemon = True
            listener.start()
        except Exception as exc:  # noqa: BLE001 - ImportError, no display, bad key, hook refused
            log.error(
                "global hotkeys unavailable (%s: %s); Ctrl+C in the terminal is the only stop",
                type(exc).__name__,
                exc,
            )
            self._listener = None
            return False
        self._listener = listener
        log.info("hotkeys: %s = kill, %s = pause/arm", self.kill_key, self.pause_key)
        return True

    def _on_press(self, key) -> None:
        # Runs on the hook thread: keep it short and never raise into the hook.
        try:
            if key == self._kill:
                self.on_kill()
            elif key == self._pause:
                self.on_pause()
        except Exception:
            log.exception("hotkey handler failed")

    def stop(self) -> None:
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                log.exception("stopping hotkey listener failed")
            self._listener = None


# -- elevation ---------------------------------------------------------------


def _process_elevated(pid: int) -> bool | None:
    """True/False if the process runs elevated, None if it cannot be determined."""
    if sys.platform != "win32":
        return None
    from ctypes import wintypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    TOKEN_QUERY = 0x0008
    TOKEN_ELEVATION = 20  # TOKEN_INFORMATION_CLASS.TokenElevation
    kernel32 = ctypes.windll.kernel32
    advapi32 = ctypes.windll.advapi32
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not process:
        # An elevated process refuses a non-elevated opener; that itself is
        # the answer we care about only when we are not elevated (caller's job).
        return None
    token = wintypes.HANDLE()
    try:
        if not advapi32.OpenProcessToken(process, TOKEN_QUERY, ctypes.byref(token)):
            return None
        try:
            elevation = wintypes.DWORD()
            size = wintypes.DWORD()
            ok = advapi32.GetTokenInformation(
                token, TOKEN_ELEVATION, ctypes.byref(elevation),
                ctypes.sizeof(elevation), ctypes.byref(size),
            )
            return bool(elevation.value) if ok else None
        finally:
            kernel32.CloseHandle(token)
    finally:
        kernel32.CloseHandle(process)


def game_is_elevated_over_us(hwnd: int | None) -> bool | None:
    """True if the game window's process is elevated and this process is not.

    None when it cannot be determined (not Windows, no window, access denied
    for an unrelated reason). Callers treat None as "unknown", not as safe.
    """
    if sys.platform != "win32" or hwnd is None:
        return None
    from ctypes import wintypes

    pid = wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    ours = _process_elevated(int(ctypes.windll.kernel32.GetCurrentProcessId()))
    if ours:
        return False  # an elevated bot can reach any game process
    theirs = _process_elevated(int(pid.value))
    if theirs is None and ours is False:
        # Opening the game failed while we are not elevated: the usual reason
        # is that the game is elevated.
        return True
    if theirs is None:
        return None
    return theirs and not ours
