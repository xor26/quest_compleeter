"""Entry point: ``python -m wowbot`` or the ``wowbot`` console script."""

from __future__ import annotations

import argparse
import logging

from .config import load_config


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wowbot")
    parser.add_argument("--config", default="configs/settings.yaml")
    parser.add_argument(
        "--live",
        action="store_true",
        help=(
            "Disable dry-run: input is sent once armed with the pause hotkey "
            "(starts paused; kill hotkey and limits in safety.*)"
        ),
    )
    parser.add_argument("--log-level", default="INFO")
    parser.add_argument(
        "--no-preview",
        action="store_true",
        help="Disable the live preview window (detections drawn on the captured frame)",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=args.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    cfg = load_config(args.config)
    if args.live:
        cfg.safety.dry_run = False

    # Imported late so ``--help`` works even before optional deps are installed.
    from .loop import run

    return run(cfg, preview=not args.no_preview)


if __name__ == "__main__":
    raise SystemExit(main())
