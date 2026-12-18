"""Install the QuestCompleeterBridge addon into the 12.x client.

Usage:
    python tools/install_addon.py                      # dirs and Interface from settings.yaml
    python tools/install_addon.py --addons-dir "C:/Game/Interface/AddOns" --interface 120001
    python tools/install_addon.py --selftest           # paint the test pattern

Copies the addon files and writes the ``.toc`` (Interface from ``--interface``
or ``wow.interface``) and ``Config.lua`` from the ``bridge`` and ``wow``
sections of the settings.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wowbot.config import BridgeConfig, load_config

ADDON = "QuestCompleeterBridge"
SOURCE = ROOT / "addon" / ADDON
LUA_FILES = ["Encoder.lua", "Readers.lua", "Vitals.lua", "Bridge.lua"]
LOAD_ORDER = ["Config.lua", *LUA_FILES]


def lua_string(value: str) -> str:
    out = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{out}"'


def lua_value(value) -> str:
    if value is None:
        return "nil"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return repr(value)
    if isinstance(value, str):
        return lua_string(value)
    if isinstance(value, list | tuple):
        return "{ " + ", ".join(lua_value(v) for v in value) + " }"
    if isinstance(value, dict):
        items = ", ".join(f"[{lua_string(str(k))}] = {lua_value(v)}" for k, v in value.items())
        return "{ " + items + " }"
    raise TypeError(f"cannot write {type(value).__name__} to Lua")


def config_lua(bridge: BridgeConfig, selftest: bool) -> str:
    range_spell = bridge.range_spell
    if range_spell is None and bridge.spells:
        range_spell = bridge.spells[0]
    fields = {
        "spells": list(bridge.spells),
        "gcd_spell": bridge.gcd_spell,
        "range_spell": range_spell,
        "block_px": bridge.block_px,
        "offset_x": bridge.offset[0],
        "offset_y": bridge.offset[1],
        "selftest": selftest,
        "curve_full_scale": bridge.curve_full_scale,
    }
    lines = ["-- Written by tools/install_addon.py; edit configs/settings.yaml instead.", ""]
    lines.append("QCB_Config = {")
    for key, value in fields.items():
        if value is not None:
            lines.append(f"    {key} = {lua_value(value)},")
    lines.append("}")
    return "\n".join(lines) + "\n"


def toc(interface: int) -> str:
    header = [
        f"## Interface: {interface}",
        "## Title: QuestCompleeterBridge",
        "## Notes: State strip for the QuestCompleeter bot",
        "## Version: 4",
        "",
    ]
    return "\n".join(header + LOAD_ORDER) + "\n"


def install(
    addons_dir: Path,
    bridge: BridgeConfig,
    interface: int | None,
    selftest: bool = False,
) -> Path:
    """Assemble the addon into ``addons_dir``; returns its folder."""
    if interface is None:
        raise ValueError("the client's Interface number is needed (wow.interface or --interface)")
    if not addons_dir.is_dir():
        raise FileNotFoundError(f"AddOns directory not found: {addons_dir}")
    target = addons_dir / ADDON
    if target.exists():
        shutil.rmtree(target)  # also clears the core/ and compat/ folders of older installs
    target.mkdir(parents=True)
    for name in LUA_FILES:
        shutil.copy2(SOURCE / name, target / name)
    (target / f"{ADDON}.toc").write_text(toc(interface), encoding="utf-8")
    (target / "Config.lua").write_text(config_lua(bridge, selftest), encoding="utf-8")
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--addons-dir", type=Path, help="default: wow.addons_dir")
    parser.add_argument("--interface", type=int, help="default: wow.interface")
    parser.add_argument("--config", type=Path, default=ROOT / "configs" / "settings.yaml")
    parser.add_argument("--selftest", action="store_true", help="paint the test pattern")
    args = parser.parse_args(argv)

    settings = load_config(args.config)
    addons_dir = args.addons_dir or (
        Path(settings.wow.addons_dir) if settings.wow.addons_dir else None
    )
    if addons_dir is None:
        parser.error("no AddOns directory: pass --addons-dir or set wow.addons_dir")
    try:
        target = install(
            addons_dir,
            settings.bridge,
            args.interface or settings.wow.interface,
            args.selftest,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"installed {ADDON} into {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
