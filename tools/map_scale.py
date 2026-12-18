"""List, set or forget measured map scales (openspec change add-navigation).

Usage:
    python tools/map_scale.py list
    python tools/map_scale.py forget <map id>          # recalibrate on the next run
    python tools/map_scale.py set <map id> <width yd> [<height yd>]

The bot measures a map the first time it navigates on it (two straight runs at
nav.run_speed) and caches the result in nav.scale_file. A scale measured while
slowed, mounted or in travel form is wrong: forget it and let the bot measure
again. Without a height, height = width / nav.map_aspect.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wowbot.config import load_config
from wowbot.nav.coords import MapScale, MapScaleStore


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=ROOT / "configs" / "settings.yaml")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    forget = sub.add_parser("forget")
    forget.add_argument("map_id", type=int)
    put = sub.add_parser("set")
    put.add_argument("map_id", type=int)
    put.add_argument("width_yd", type=float)
    put.add_argument("height_yd", type=float, nargs="?")
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    store = MapScaleStore(cfg.nav.scale_file)
    if args.cmd == "list":
        items = store.items()
        if not items:
            print(f"no measured maps in {cfg.nav.scale_file}")
        for map_id, s in items:
            print(f"map {map_id}: {s.width_yd:.0f} x {s.height_yd:.0f} yd ({s.measured})")
    elif args.cmd == "forget":
        if not store.forget(args.map_id):
            print(f"map {args.map_id} is not in {cfg.nav.scale_file}")
            return 1
        print(f"forgot map {args.map_id}; it is measured again on the next run")
    else:
        if args.width_yd <= 0 or (args.height_yd is not None and args.height_yd <= 0):
            parser.error("sizes must be positive")
        height = args.height_yd if args.height_yd is not None else args.width_yd / cfg.nav.map_aspect
        store.put(args.map_id, MapScale(args.width_yd, height, "set"))
        print(f"map {args.map_id}: {args.width_yd:.0f} x {height:.0f} yd")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
