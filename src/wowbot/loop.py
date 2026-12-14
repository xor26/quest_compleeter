"""Real-time loop: capture -> perceive -> decide -> act.

The capture thread owns frame acquisition; this loop always consumes the newest
frame and drops stale ones, so a slow detector never builds a backlog.

With preview enabled (default) the newest frame is shown in a window with the
model's detections, tracker IDs, and a status HUD drawn on top - press q/ESC or
close the window to stop the bot.
"""

from __future__ import annotations

import logging
import time

from .brain.fsm import Brain
from .brain.state import GameState
from .capture.grabber import make_grabber
from .config import Settings
from .control.input import InputController
from .control.safety import Safety
from .perception.classify import Classifier
from .perception.detector import make_detector
from .preview import PreviewWindow
from .telemetry.metrics import LatencyTracker

log = logging.getLogger(__name__)

_LIVE_COLOR = (0, 0, 255)  # BGR red
_DRY_COLOR = (0, 200, 0)  # BGR green


def run(cfg: Settings, *, preview: bool = True) -> int:
    safety = Safety(cfg.safety)
    grabber = make_grabber(cfg.capture)
    detector = make_detector(cfg.perception)
    classifier = Classifier(ocr_enabled=cfg.perception.ocr)
    if cfg.perception.ocr:
        # Pay the one-time model-load cost before capture starts, not on the
        # first frames where it would stall the loop for ~1.7 s.
        log.info("warming up OCR engine ...")
        classifier.warmup()
    brain = Brain(cfg)
    controller = InputController(
        cfg.control,
        safety,
        window_title=cfg.window.title,
        require_foreground=cfg.window.require_foreground,
    )
    metrics = LatencyTracker()
    window = PreviewWindow() if preview else None

    grabber.start()
    log.info(
        "running: detector=%s dry_run=%s backend=%s preview=%s",
        cfg.perception.detector,
        cfg.safety.dry_run,
        cfg.capture.backend,
        preview,
    )
    last_ts: float | None = None
    try:
        while not safety.stop_requested:
            frame = grabber.latest()
            if frame is None:
                if window is not None and not window.show_placeholder(
                    (
                        "waiting for capture ...",
                        "if this persists: check capture.monitor,",
                        "and use windowed/borderless fullscreen.",
                    )
                ):
                    safety.request_stop()
                time.sleep(0.001)
                continue

            image, ts = frame
            if ts == last_ts:
                # The capture thread has not produced a new frame: re-running
                # YOLO (and repainting the window) would burn CPU for nothing.
                time.sleep(0.001)
                continue
            last_ts = ts
            t0 = time.perf_counter()
            targets = list(detector.detect(image, ts))
            classifier.classify(image, targets)  # reaction/name/level enrichment
            t1 = time.perf_counter()

            state = GameState(timestamp=ts, targets=list(targets))
            action = brain.tick(state)
            if action is not None:
                controller.perform(action)
            t2 = time.perf_counter()

            detect_ms = (t1 - t0) * 1000.0
            metrics.record(detect_ms=detect_ms, decide_ms=(t2 - t1) * 1000.0)

            if window is not None:
                hud = [
                    (
                        (
                            f"fps={metrics.fps:4.1f}  detect={detect_ms:5.1f}ms  "
                            f"targets={len(targets)}  state={brain.state.value}  "
                            f"key={action.key if action else '-'}"
                        ),
                        (255, 255, 255),
                    ),
                    (
                        "DRY-RUN: input suppressed"
                        if cfg.safety.dry_run
                        else "LIVE: input is being sent",
                        _DRY_COLOR if cfg.safety.dry_run else _LIVE_COLOR,
                    ),
                ]
                if not window.show(image, targets, hud):
                    safety.request_stop()
    except KeyboardInterrupt:
        log.info("interrupted")
    finally:
        grabber.stop()
        classifier.close()
        if window is not None:
            window.close()
        metrics.log_summary()
    return 0
