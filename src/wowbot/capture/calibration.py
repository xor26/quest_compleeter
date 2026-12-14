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


def _ensure_dpi_aware() -> None:
    """Make window geometry come back in physical pixels (what capture sees).

    Without this, a display at 125-150 % scaling reports logical sizes. mss
    sets the same awareness on import; doing it here too keeps the helpers
    correct on their own. Best-effort: older Windows lacks shcore.
    """
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # per-monitor aware
    except (AttributeError, OSError):
        pass


def client_rect(hwnd: int) -> tuple[int, int, int, int]:
    """Return (left, top, width, height) of the window's client area, in screen px.

    ``GetClientRect`` alone is relative to the window (left/top are always 0);
    ``ClientToScreen`` moves the origin to virtual-screen coordinates, the
    space mss captures in.
    """
    if not _IS_WINDOWS:
        raise RuntimeError("client_rect is Windows-only")
    _ensure_dpi_aware()
    rect = wintypes.RECT()
    ctypes.windll.user32.GetClientRect(hwnd, ctypes.byref(rect))
    origin = wintypes.POINT(0, 0)
    ctypes.windll.user32.ClientToScreen(hwnd, ctypes.byref(origin))
    return origin.x, origin.y, rect.right - rect.left, rect.bottom - rect.top


def window_region(title: str) -> tuple[int, int, int, int] | None:
    """Client rect of the window titled ``title``, or None if it is not found
    (or minimized: a minimized window has an empty client area)."""
    hwnd = find_window(title)
    if hwnd is None:
        return None
    left, top, width, height = client_rect(hwnd)
    if width <= 0 or height <= 0:
        return None
    return left, top, width, height
