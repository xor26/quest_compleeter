"""Install the QuestCompleeterBridge addon for one game client.

Usage:
    python tools/install_addon.py --client wotlk --addons-dir "C:/WoW335/Interface/AddOns"
    python tools/install_addon.py --client vanilla            # addons dir from settings.yaml
    python tools/install_addon.py --client tbc --selftest      # paint the test pattern
    python tools/install_addon.py --client modern --interface 120001   # 12.x, own server

Copies the shared core plus only that client's compat file, and writes the
``.toc`` (Interface 11200 / 20400 / 30300; for ``modern`` the number from
``--interface`` or ``wow.interface``) and ``Config.lua`` from the
``bridge`` and ``wow`` sections of the settings. Run once per installed client.

Zone ids: if ``data/questdb/<client>/zones_<locale>.json`` exists (written by
the quest database import), its name -> id table goes into ``Config.lua``;
otherwise the addon reports zone id 0 (unknown). ``--zones`` overrides the path.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wowbot.config import BridgeConfig, load_config

ADDON = "QuestCompleeterBridge"
SOURCE = ROOT / "addon" / ADDON
CLIENTS = {
    "vanilla": {"interface": 11200, "name": "1.12.1"},
    "tbc": {"interface": 20400, "name": "2.4.3"},
    "wotlk": {"interface": 30300, "name": "3.3.5a"},
    # 12.x builds differ between servers: the Interface number comes from config.
    "modern": {"interface": None, "name": "12.x"},
}
LOAD_ORDER = ["Config.lua", "core/Encoder.lua", "core/Readers.lua", None, "core/Bridge.lua"]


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


def config_lua(
    client: str,
    bridge: BridgeConfig,
    zones: dict[str, int] | None,
    selftest: bool,
) -> str:
    range_spell = bridge.range_spell
    if range_spell is None and client != "vanilla" and bridge.spells:
        range_spell = bridge.spells[0]
    fields = {
        "client": client,
        "spells": list(bridge.spells),
        "gcd_spell": bridge.gcd_spell,
        "range_spell": range_spell,
        "range_action_slot": bridge.range_action_slot,
        "block_px": bridge.block_px,
        "offset_x": bridge.offset[0],
        "offset_y": bridge.offset[1],
        "selftest": selftest,
        "zones": zones,
        "curve_full_scale": bridge.curve_full_scale if client == "modern" else None,
    }
    lines = ["-- Written by tools/install_addon.py; edit configs/settings.yaml instead.", ""]
    lines.append("QCB_Config = {")
    for key, value in fields.items():
        if value is not None:
            lines.append(f"    {key} = {lua_value(value)},")
    lines.append("}")
    return "\n".join(lines) + "\n"


def toc(client: str, interface: int | None = None) -> str:
    files = [f if f is not None else f"compat/{client}.lua" for f in LOAD_ORDER]
    header = [
        f"## Interface: {interface or CLIENTS[client]['interface']}",
        "## Title: QuestCompleeterBridge",
        f"## Notes: State strip for the QuestCompleeter bot ({CLIENTS[client]['name']})",
        "## Version: 1",
        "",
    ]
    # Backslashes: what these clients' .toc parsers expect for subfolders.
    return "\n".join(header + [f.replace("/", "\\") for f in files]) + "\n"


def load_zones(path: Path | None) -> dict[str, int] | None:
    if path is None or not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return {str(k): int(v) for k, v in data.items()}


def install(
    client: str,
    addons_dir: Path,
    bridge: BridgeConfig,
    zones: dict[str, int] | None = None,
    selftest: bool = False,
    interface: int | None = None,
) -> Path:
    """Assemble the addon for ``client`` into ``addons_dir``; returns its folder.

    ``interface`` is required for ``modern`` and ignored for the other clients.
    """
    if client not in CLIENTS:
        raise ValueError(f"unknown client {client!r}; expected one of {sorted(CLIENTS)}")
    if client == "modern" and interface is None:
        raise ValueError("the modern client needs its Interface number (wow.interface)")
    if client != "modern":
        interface = None
    if not addons_dir.is_dir():
        raise FileNotFoundError(f"AddOns directory not found: {addons_dir}")
    if client == "vanilla" and bridge.range_action_slot is None:
        print("note: bridge.range_action_slot is not set; vanilla reports range as unavailable")
    target = addons_dir / ADDON
    if target.exists():
        shutil.rmtree(target)
    (target / "core").mkdir(parents=True)
    (target / "compat").mkdir()
    for name in ("Encoder.lua", "Readers.lua", "Bridge.lua"):
        shutil.copy2(SOURCE / "core" / name, target / "core" / name)
    shutil.copy2(SOURCE / "compat" / f"{client}.lua", target / "compat" / f"{client}.lua")
    (target / f"{ADDON}.toc").write_text(toc(client, interface), encoding="utf-8")
    (target / "Config.lua").write_text(
        config_lua(client, bridge, zones, selftest), encoding="utf-8"
    )
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--client", choices=sorted(CLIENTS), help="default: wow.client")
    parser.add_argument("--addons-dir", type=Path, help="default: wow.addons_dir")
    parser.add_argument("--config", type=Path, default=ROOT / "configs" / "settings.yaml")
    parser.add_argument("--zones", type=Path, help="zone name -> id JSON")
    parser.add_argument("--selftest", action="store_true", help="paint the test pattern")
    parser.add_argument("--interface", type=int, help="modern only; default: wow.interface")
    args = parser.parse_args(argv)

    settings = load_config(args.config)
    client = args.client or settings.wow.client
    addons_dir = args.addons_dir or (
        Path(settings.wow.addons_dir) if settings.wow.addons_dir else None
    )
    if addons_dir is None:
        parser.error("no AddOns directory: pass --addons-dir or set wow.addons_dir")
    zones_path = args.zones or (
        ROOT / "data" / "questdb" / client / f"zones_{settings.wow.locale}.json"
    )
    zones = load_zones(zones_path)
    if zones is None:
        print(f"note: no zone table at {zones_path}; the addon reports zone id 0")
    try:
        target = install(
            client,
            addons_dir,
            settings.bridge,
            zones,
            args.selftest,
            interface=args.interface or settings.wow.interface,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"installed {ADDON} for {client} ({CLIENTS[client]['name']}) into {target}")
    if client != settings.wow.client:
        print(f"note: wow.client in the settings is {settings.wow.client!r}, not {client!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
