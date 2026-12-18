"""Record a route while you walk it (openspec change add-navigation).

Usage:
    python tools/record_route.py --name goldshire-loop --loop [--spacing 10]
                                 [--config configs/settings.yaml]

Reads only the bridge strip (no detector, no input is ever sent). Walk the path
in game; a waypoint is saved every --spacing yards and whenever the map id
changes. Stop with the kill hotkey (F12 by default) or Ctrl+C: the route is
written to <nav.routes_dir>/<name>.json. --loop marks a grind path that the bot
walks round and round; without it the route is one-way travel.

Distances use the map's measured scale (tools/map_scale.py); on a map that has
none yet, nav.default_map_yd is a guess and the spacing is only approximate.
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wowbot.config import load_config
from wowbot.nav.coords import MapScale, MapScaleStore
from wowbot.nav.route import RouteRecorder, route_path, save_route


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--name", required=True, help="route name (letters, digits, - _ .)")
    parser.add_argument("--loop", action="store_true", help="a grind loop, not one-way travel")
    parser.add_argument("--spacing", type=float, default=10.0, help="yards between waypoints")
    parser.add_argument("--config", type=Path, default=ROOT / "configs" / "settings.yaml")
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    try:
        path = route_path(cfg.nav.routes_dir, args.name)
    except ValueError as exc:
        parser.error(str(exc))
    if path.exists():
        print(f"note: {path} exists and will be overwritten when you stop")

    from wowbot.capture.grabber import make_grabber
    from wowbot.control.hotkeys import HotkeyListener
    from wowbot.perception.bridge import BridgeReader

    store = MapScaleStore(cfg.nav.scale_file)
    warned: set[int] = set()

    def scale_for(map_id: int) -> MapScale:
        scale = store.get(map_id)
        if scale is None:
            if map_id not in warned:
                print(f"note: map {map_id} has no measured scale; spacing is a guess")
                warned.add(map_id)
            scale = MapScale(cfg.nav.default_map_yd, cfg.nav.default_map_yd / cfg.nav.map_aspect)
        return scale

    recorder = RouteRecorder(args.name, args.spacing, scale_for, loop=args.loop)
    stop = threading.Event()
    hotkeys = HotkeyListener(cfg.safety.kill_hotkey, cfg.safety.pause_hotkey,
                             on_kill=stop.set, on_pause=lambda: None)
    hotkeys.start()
    grabber = make_grabber(cfg.capture, window_title=cfg.window.title)
    reader = BridgeReader.from_config(cfg.bridge)
    grabber.start()
    print(f"recording {args.name}: walk the path, then press {cfg.safety.kill_hotkey} or Ctrl+C")
    last_ts = None
    offline_since: float | None = None
    try:
        while not stop.is_set():
            frame = grabber.latest()
            if frame is None or frame[1] == last_ts:
                time.sleep(0.01)
                continue
            image, last_ts = frame
            p = reader.read(image, last_ts).player
            if p is None:
                offline_since = offline_since or time.monotonic()
                if time.monotonic() - offline_since > 3.0:
                    print("bridge offline: check the strip with python main.py (dry-run)")
                    offline_since = time.monotonic()
                continue
            offline_since = None
            if recorder.add(p.map_id, p.map_x, p.map_y):
                n = len(recorder.route.waypoints)
                print(f"waypoint {n}: map {p.map_id} xy {p.map_x * 100:.2f},{p.map_y * 100:.2f}")
    except KeyboardInterrupt:
        pass
    finally:
        grabber.stop()
        hotkeys.stop()
    if len(recorder.route.waypoints) < 2:
        print("fewer than 2 waypoints: nothing saved")
        return 1
    saved = save_route(cfg.nav.routes_dir, recorder.route)
    print(f"saved {len(recorder.route.waypoints)} waypoints to {saved}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
