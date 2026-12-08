"""Thin launcher so ``python main.py`` works without an editable install."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from wowbot.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())



