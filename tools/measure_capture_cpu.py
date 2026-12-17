"""Live capture-thread CPU: what a pacing/backend setting costs with the game up.

Usage:
    python tools/measure_capture_cpu.py                     # fps 20,60 from settings
    python tools/measure_capture_cpu.py --fps 60 --window 10
    python tools/measure_capture_cpu.py --backend bettercam # compare backends

Runs the bot's own grabber in isolation - no detector, OCR or preview - so the
only CPU in this process is the capture thread. Self-CPU is read with
``time.process_time()`` over a timed window (cross-process CPU reads are not
reliable on every host), together with the grab rate. One row per ``--fps``
value; compare rows to see what ``capture.target_fps`` or ``capture.backend``
costs while the game is running.

Interpretation: the thread sleeps ``interval - grab_time`` between grabs, so
CPU % should track ``grabs/s x grab cost``. If a faster target barely moves
the grab rate, the grab itself - not the pacing - is the limit.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from wowbot.capture.grabber import make_grabber
from wowbot.config import load_config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", default="configs/settings.yaml")
    parser.add_argument(
        "--fps",
        default="20,60",
        help="comma list of capture.target_fps values to compare",
    )
    parser.add_argument("--window", type=float, default=8.0, help="timed seconds per run")
    parser.add_argument("--warmup", type=float, default=2.0, help="untimed seconds per run")
    parser.add_argument(
        "--backend",
        default=None,
        choices=("mss", "bettercam"),
        help="override capture.backend (default: the config's)",
    )
    return parser


def measure(cfg, fps: int, window: float, warmup: float) -> dict[str, float]:
    """Start the grabber at ``fps`` and report self-CPU over ``window`` seconds."""
    capture = cfg.capture.model_copy(update={"target_fps": fps})
    grabber = make_grabber(capture, window_title=cfg.window.title)
    grabber.start()
    try:
        time.sleep(warmup)
        grabs0, cpu0, t0 = grabber.grabs, time.process_time(), time.perf_counter()
        time.sleep(window)
        grabs1, cpu1, t1 = grabber.grabs, time.process_time(), time.perf_counter()
    finally:
        grabber.stop()
    elapsed = t1 - t0
    cpu = cpu1 - cpu0
    grabs = grabs1 - grabs0
    return {
        "fps": fps,
        "grabs": grabs,
        "grabs_s": grabs / elapsed if elapsed else 0.0,
        "cpu_s": cpu,
        "pct_core": cpu / elapsed * 100.0 if elapsed else 0.0,
        "ms_per_grab": cpu / grabs * 1000.0 if grabs else 0.0,
    }


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cfg = load_config(args.config)
    if args.backend:
        cfg = cfg.model_copy(
            update={"capture": cfg.capture.model_copy(update={"backend": args.backend})}
        )
    values = [int(v) for v in args.fps.split(",") if v.strip()]

    print(
        f"backend={cfg.capture.backend} monitor={cfg.capture.monitor} "
        f"region={cfg.capture.region} window={args.window:.0f}s warmup={args.warmup:.0f}s"
    )
    print(f"{'target fps':>11} {'grabs':>7} {'grabs/s':>8} {'CPU s':>7} {'% one core':>10} {'ms/grab':>9}")
    for fps in values:
        row = measure(cfg, fps, args.window, args.warmup)
        print(
            f"{row['fps']:>11} {row['grabs']:>7.0f} {row['grabs_s']:>8.1f} "
            f"{row['cpu_s']:>7.2f} {row['pct_core']:>10.1f} {row['ms_per_grab']:>9.2f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
