"""Windows window discovery and geometry helpers.

Used to (a) refuse to send input unless the game is foreground and (b) compute
the client-area rect instead of assuming the window sits at (0, 0).
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

_IS_WINDOWS = sys.platform == "win32"


def find_window(title: str) -> int | None:
    """Return the HWND of the first top-level window with this exact title."""
    if not _IS_WINDOWS:
        return None
    hwnd = ctypes.windll.user32.FindWindowW(None, title)
    return int(hwnd) or None


def is_foreground(hwnd: int) -> bool:
    """True if ``hwnd`` is the current foreground window."""
    if not _IS_WINDOWS:
        return False
    return int(ctypes.windll.user32.GetForegroundWindow()) == hwnd


def client_rect(hwnd: int) -> tuple[int, int, int, int]:
    """Return (left, top, width, height) of the window's client area, in screen px."""
    if not _IS_WINDOWS:
        raise RuntimeError("client_rect is Windows-only")
    rect = wintypes.RECT()
    ctypes.windll.user32.GetClientRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
