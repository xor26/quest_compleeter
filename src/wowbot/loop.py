"""Real-time loop: capture -> perceive -> decide -> act.

The capture thread owns frame acquisition; this loop always consumes the newest
frame and drops stale ones, so a slow detector never builds a backlog.

With preview enabled (default) the newest frame is shown in a window with the
model's detections, tracker IDs, and a status HUD drawn on top - press q/ESC or
close the window to stop the bot.
"""

from __future__ import annotations

import logging
import random
import time

from .brain.fsm import Brain
from .brain.state import GameState
from .capture.calibration import find_window
from .capture.grabber import make_grabber
from .config import Settings
from .control.hotkeys import HotkeyListener, game_is_elevated_over_us
from .control.input import InputController
from .control.safety import Safety
from .perception.bridge import BridgeReader, hud_text
from .perception.classify import Classifier
from .perception.detector import make_detector
from .preview import PreviewWindow
from .telemetry.metrics import LatencyTracker
from .telemetry.recorder import Recorder

log = logging.getLogger(__name__)

_MODE_COLORS = {  # BGR
    "LIVE": (0, 0, 255),
    "PAUSED": (0, 200, 255),
    "DRY-RUN": (0, 200, 0),
    "STOPPED": (200, 200, 200),
}


def _mode_line(safety: Safety) -> tuple[str, tuple[int, int, int]]:
    mode = safety.mode()
    c = safety.cfg
    text = {
        "LIVE": "LIVE: input is being sent",
        "PAUSED": f"PAUSED: input suppressed - {c.pause_hotkey} to arm",
        "DRY-RUN": "DRY-RUN: input suppressed",
        "STOPPED": f"STOPPED: {safety.stop_reason}",
    }[mode]
    minutes = safety.remaining_s() / 60.0
    return f"{text}  |  {c.kill_hotkey} kill  {minutes:.0f} min left", _MODE_COLORS[mode]


def _arm_check(safety: Safety, hotkeys: HotkeyListener, window_title: str) -> None:
    """Keep live input paused (unarmable) when the operator could not stop it."""
    if not safety.live:
        return
    log.warning("LIVE mode, input starts PAUSED. Limits: %s", safety.describe_limits())
    if not hotkeys.running:
        safety.refuse_live("no global kill hotkey")
        return
    if game_is_elevated_over_us(find_window(window_title)):
        safety.refuse_live(
            "the game runs as administrator (or could not be inspected) and this "
            "process does not, so hotkeys and input would not reach it"
        )
        return
    log.warning("press %s to arm input", safety.cfg.pause_hotkey)


def run(cfg: Settings, *, preview: bool = True) -> int:
    safety = Safety(cfg.safety)
    grabber = make_grabber(cfg.capture, window_title=cfg.window.title)
    detector = make_detector(cfg.perception)
    classifier = Classifier(
        ocr_enabled=cfg.perception.ocr,
        ocr_threads=cfg.perception.ocr_threads,
        ocr_mode=cfg.perception.ocr_mode,
    )
    if cfg.perception.ocr:
        # Pay the one-time model-load cost before capture starts, not on the
        # first frames where it would stall the loop for ~1.7 s.
        log.info("warming up OCR engine ...")
        classifier.warmup()
    # The seed of the GCD pads goes into the recording, so a replay gets the same pads.
    seed = random.randrange(2**32)
    brain = Brain(cfg, rng=random.Random(seed))
    controller = InputController(
        cfg.control,
        safety,
        window_title=cfg.window.title,
        require_foreground=cfg.window.require_foreground,
    )
    hotkeys = HotkeyListener(
        cfg.safety.kill_hotkey,
        cfg.safety.pause_hotkey,
        on_kill=lambda: safety.request_stop(f"kill hotkey ({cfg.safety.kill_hotkey})"),
        on_pause=safety.toggle_pause,
    )
    hotkeys.start()
    _arm_check(safety, hotkeys, cfg.window.title)
    metrics = LatencyTracker()
    bridge = BridgeReader.from_config(cfg.bridge, cfg.wow.client) if cfg.bridge.enabled else None
    if bridge is not None:
        log.info("bridge: expecting the %s client's strip", cfg.wow.client)
    window = (
        PreviewWindow(max_width=cfg.preview.max_width, fps=cfg.preview.fps) if preview else None
    )

    recorder = Recorder(cfg, seed=seed).start() if cfg.telemetry.enabled else None

    grabber.start()
    safety.start()  # runtime and stale-capture clocks count from here
    log.info(
        "running: detector=%s dry_run=%s backend=%s preview=%s",
        cfg.perception.detector,
        cfg.safety.dry_run,
        cfg.capture.backend,
        preview,
    )
    last_ts: float | None = None
    try:
        while safety.check():
            frame = grabber.latest()
            if frame is None:
                if window is not None and not window.show_placeholder(
                    (
                        "waiting for capture ...",
                        "if this persists: check capture.monitor,",
                        "and use windowed/borderless fullscreen.",
                    )
                ):
                    safety.request_stop("preview window closed")
                time.sleep(0.001)
                continue

            image, ts = frame
            if ts == last_ts:
                # The capture thread has not produced a new frame: re-running
                # YOLO (and repainting the window) would burn CPU for nothing.
                time.sleep(0.001)
                continue
            last_ts = ts
            safety.note_frame()
            t0 = time.perf_counter()
            stages: dict[str, float] = {"capture_age": (t0 - ts) * 1000.0}
            targets = list(detector.detect(image, ts))
            t1 = time.perf_counter()
            # Detectors that report their own split (YOLO) replace the lump sum.
            split = getattr(detector, "last_timings", None)
            stages.update(split if split else {"infer": (t1 - t0) * 1000.0})
            classifier.classify(image, targets)  # reaction/name/level enrichment
            t2 = time.perf_counter()
            stages["classify"] = (t2 - t1) * 1000.0

            reading = bridge.read(image, ts) if bridge is not None else None
            t_bridge = time.perf_counter()
            if bridge is not None:
                stages["bridge"] = (t_bridge - t2) * 1000.0
            t2 = t_bridge

            state = GameState(
                timestamp=ts,
                targets=list(targets),
                player=reading.player if reading is not None else None,
                frame_width=image.shape[1],
            )
            decided_at = time.perf_counter()
            action = brain.tick(state)
            if action is not None:
                controller.perform(action)
            t3 = time.perf_counter()
            stages["decide"] = (t3 - t2) * 1000.0
            if recorder is not None:
                # Queues only; the stage timing shows if that ever costs anything.
                recorder.record(
                    ts=ts, clock=decided_at, frame=image, targets=targets, reading=reading,
                    state=brain.state.value, action=action, stages=stages,
                )
                t_rec = time.perf_counter()
                stages["record"] = (t_rec - t3) * 1000.0
                t3 = t_rec

            if window is not None:
                hud = [
                    (
                        (
                            f"fps={metrics.fps:4.1f}  targets={len(targets)}  "
                            f"state={brain.state.value}  key={f'{action.key} ({action.reason})' if action else '-'}"
                        ),
                        (255, 255, 255),
                    ),
                    (metrics.hud_line(), (200, 200, 200)),
                    (
                        hud_text(reading),
                        (0, 220, 255) if reading is not None and not reading.online
                        else (200, 255, 200),
                    ),
                    _mode_line(safety),
                ]
                if not window.show(image, targets, hud):
                    safety.request_stop("preview window closed")
                stages["preview"] = (time.perf_counter() - t3) * 1000.0
            metrics.record(stages)
    except KeyboardInterrupt:
        safety.request_stop("interrupted (Ctrl+C)")
    finally:
        # Keys first: nothing below may leave a key held down in the game.
        controller.close()
        hotkeys.stop()
        if safety.stop_reason:
            log.info("stopped: %s", safety.stop_reason)
        grabber.stop()
        classifier.close()
        if recorder is not None:
            recorder.close()
        if window is not None:
            window.close()
        metrics.log_summary()
    return 0
