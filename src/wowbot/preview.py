"""Live preview window: the captured frame with detections drawn on top.

Pure drawing lives in ``draw_overlay`` / ``render_placeholder`` (no GUI calls,
unit-testable); ``PreviewWindow`` owns the cv2 window, downscales big captures
for display, and degrades to a no-op if the GUI stack is unavailable, so a
broken preview never takes the bot loop down.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence

import numpy as np

from .perception.types import Target

log = logging.getLogger(__name__)

WINDOW_TITLE = "QuestCompleeter"
# Capture is native monitor resolution (e.g. 3440x1440); the window must fit
# on screen, so display is capped and the annotated frame is scaled down.
MAX_DISPLAY_WIDTH = 1600
_QUIT_KEYS = {27, ord("q")}  # ESC or q
_WHITE = (255, 255, 255)

# BGR, keyed by Target.reaction.
_REACTION_COLORS: dict[str, tuple[int, int, int]] = {
    "hostile": (0, 0, 255),
    "neutral": (0, 255, 255),
    "friendly": (0, 255, 0),
    "tapped": (0, 165, 255),
    "unknown": (200, 200, 200),
}

# Target.reaction -> the word shown in the box label.
_REACTION_WORDS: dict[str, str] = {
    "hostile": "foe",
    "friendly": "friend",
    "neutral": "neutral",
    "unknown": "unknown",
}


def label_for(target: Target) -> str:
    """Build the box label: `Name Lv<level> foe|friend|neutral`.

    Unset fields are omitted; reaction is always present (``unknown`` when the
    classifier could not decide).
    """
    parts: list[str] = []
    if target.name:
        parts.append(target.name)
    if target.level is not None:
        parts.append(f"Lv{target.level}")
    parts.append(_REACTION_WORDS.get(target.reaction, "unknown"))
    return " ".join(parts)


# A HUD line is either plain text (white) or (text, BGR color).
HudLine = str | tuple[str, tuple[int, int, int]]


def draw_overlay(
    frame: np.ndarray,
    targets: Sequence[Target],
    hud: Sequence[HudLine] = (),
    scale: float = 1.0,
) -> np.ndarray:
    """Return a BGR copy of ``frame`` with boxes, labels, and HUD strip drawn.

    Accepts the BGRA frames the grabber yields. Never mutates the input.
    With ``scale`` < 1 the frame is shrunk *first* and boxes are drawn at
    scaled coordinates, so the cost follows the display size, not the capture
    resolution (a 3440x1440 frame is never colour-converted or drawn on).
    """
    import cv2  # lazy: keep the module importable without the GUI stack

    if scale != 1.0:
        size = (max(1, round(frame.shape[1] * scale)), max(1, round(frame.shape[0] * scale)))
        frame = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
    if frame.ndim == 3 and frame.shape[2] == 4:
        image = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
    elif scale != 1.0:
        image = frame  # already a fresh array from resize
    else:
        image = frame.copy()

    height = image.shape[0]
    thickness = max(2, height // 360)
    font_scale = 0.5 * max(1.0, height / 720)
    text_thickness = max(1, thickness // 2)

    for target in targets:
        x, y, w, h = (round(v * scale) for v in target.bbox)
        color = _REACTION_COLORS.get(target.reaction, _REACTION_COLORS["unknown"])
        cv2.rectangle(image, (x, y), (x + w, y + h), color, thickness)
        label = label_for(target)
        # Keep the label on screen when the box hugs the top or bottom edge.
        label_y = y - 8 if y >= 24 else y + h + int(18 * font_scale)
        cv2.putText(
            image,
            label,
            (x, label_y),
            cv2.FONT_HERSHEY_SIMPLEX,
            font_scale,
            color,
            text_thickness,
            cv2.LINE_AA,
        )

    if hud:
        line_height = int(20 * font_scale) + 6
        strip_height = 6 + line_height * len(hud)
        cv2.rectangle(image, (0, 0), (image.shape[1] - 1, strip_height - 1), (0, 0, 0), -1)
        for i, entry in enumerate(hud):
            text, color = (entry, _WHITE) if isinstance(entry, str) else entry
            baseline = 6 + line_height * i + int(15 * font_scale)
            cv2.putText(
                image,
                text,
                (8, baseline),
                cv2.FONT_HERSHEY_SIMPLEX,
                font_scale,
                color,
                text_thickness,
                cv2.LINE_AA,
            )
    return image


def render_placeholder(lines: Sequence[str], size: tuple[int, int] = (960, 540)) -> np.ndarray:
    """Black canvas with centered-ish status text (used before the first frame)."""
    import cv2  # lazy

    width, height = size
    image = np.zeros((height, width, 3), dtype=np.uint8)
    for i, line in enumerate(lines):
        cv2.putText(
            image,
            line,
            (24, 48 + 40 * i),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (240, 240, 240),
            2,
            cv2.LINE_AA,
        )
    return image


class PreviewWindow:
    """cv2 window wrapper. All methods are safe to call: failures disable it.

    Repaints are capped at ``fps``; between repaints ``show`` only polls window
    events, so quit keys stay responsive at any loop rate.
    """

    def __init__(self, max_width: int = MAX_DISPLAY_WIDTH, fps: float = 15.0) -> None:
        self._enabled = True
        self._opened = False
        self._last_placeholder = 0.0
        self._last_paint = 0.0
        self.max_width = max_width
        self.min_interval = 1.0 / fps if fps > 0 else 0.0

    @property
    def enabled(self) -> bool:
        return self._enabled

    def _disable(self, exc: Exception) -> None:
        if self._enabled:
            log.warning("preview disabled: %s", exc)
        self._enabled = False

    def show(
        self,
        frame: np.ndarray,
        targets: Sequence[Target],
        hud: Sequence[HudLine] = (),
    ) -> bool:
        """Draw one annotated frame. Returns False when the user asked to quit."""
        if not self._enabled:
            return True
        try:
            import cv2  # lazy

            now = time.perf_counter()
            if self._opened and now - self._last_paint < self.min_interval:
                return self._poll(cv2)
            self._last_paint = now
            width = frame.shape[1]
            scale = self.max_width / width if width > self.max_width else 1.0
            cv2.imshow(WINDOW_TITLE, draw_overlay(frame, targets, hud, scale=scale))
            self._opened = True
            return self._poll(cv2)
        except Exception as exc:  # noqa: BLE001 - headless build, missing DLL, ...
            # A broken preview must never take the bot loop down.
            self._disable(exc)
            return True

    def show_placeholder(self, lines: Sequence[str]) -> bool:
        """Show status text until the first frame arrives (throttled to 10 Hz)."""
        if not self._enabled:
            return True
        try:
            import cv2  # lazy

            now = time.perf_counter()
            if now - self._last_placeholder >= 0.1:
                cv2.imshow(WINDOW_TITLE, render_placeholder(lines))
                self._opened = True
                self._last_placeholder = now
            return self._poll(cv2)
        except Exception as exc:  # noqa: BLE001 - same contract as show()
            self._disable(exc)
            return True

    def _poll(self, cv2) -> bool:
        """Process window events; False on q/ESC or the window's close button."""
        try:
            key = cv2.waitKey(1) & 0xFF
            if key in _QUIT_KEYS:
                return False
            if self._opened and cv2.getWindowProperty(WINDOW_TITLE, cv2.WND_PROP_VISIBLE) < 1:
                return False
        except Exception:  # noqa: BLE001 - window gone mid-poll means quit
            return False
        return True

    def close(self) -> None:
        if self._opened and self._enabled:
            try:
                import cv2  # lazy

                cv2.destroyWindow(WINDOW_TITLE)
            except Exception:  # noqa: BLE001, S110 - best-effort teardown
                pass
        self._opened = False
