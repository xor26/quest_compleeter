"""The bridge addon's Lua, run against a fake WoW API and decoded by Python.

Runs the real addon files under Lua 5.1 (lupa) with a per-client fake API:
only the functions that client really has are defined, and the 1.12.1 fake
calls handlers through the ``event``/``arg1`` globals like that client does.
The painted textures are rendered into a frame and decoded with
``wowbot.perception.bridge``, so the Lua encoder and the Python decoder are
checked against each other, not each against its own idea of the format.
"""

from __future__ import annotations

import math
import re
import sys
from pathlib import Path

import numpy as np
import pytest

from wowbot.config import BridgeConfig
from wowbot.perception.bridge import decode_strip, render_strip

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "addon" / "QuestCompleeterBridge"
LUA_FILES = sorted(ADDON.rglob("*.lua"))

sys.path.insert(0, str(ROOT / "tools"))
import install_addon

# -- Lua 5.0 / 5.1 common subset lint ------------------------------------------------

_FORBIDDEN = [
    (re.compile(r"#"), "# length operator (5.1 only)"),
    (re.compile(r"%"), "% operator (5.1 only)"),
    (re.compile(r"\.\.\."), "varargs (5.0 uses arg)"),
    (re.compile(r"\bselect\s*\("), "select (5.1 only)"),
    (re.compile(r"\bgmatch\b"), "string.gmatch (5.0 has gfind)"),
    (re.compile(r"\bbit\."), "bit library"),
    (re.compile(r"SetColorTexture"), "SetColorTexture (not in these clients)"),
    (re.compile(r"\bC_[A-Z]\w*"), "C_ namespaces (not in these clients)"),
]


def _strip_strings_and_comments(src: str) -> str:
    src = re.sub(r"--\[\[.*?\]\]", "", src, flags=re.DOTALL)
    src = re.sub(r"--[^\n]*", "", src)
    src = re.sub(r'"(?:\\.|[^"\\])*"', '""', src)
    return re.sub(r"'(?:\\.|[^'\\])*'", "''", src)


@pytest.mark.parametrize("path", LUA_FILES, ids=lambda p: p.name)
def test_lua_uses_common_subset(path: Path) -> None:
    code = _strip_strings_and_comments(path.read_text(encoding="utf-8"))
    for lineno, line in enumerate(code.splitlines(), 1):
        for pattern, why in _FORBIDDEN:
            assert not pattern.search(line), f"{path.name}:{lineno}: {why}: {line.strip()}"


def test_lint_catches_forbidden_code() -> None:
    code = _strip_strings_and_comments('local n = #t -- "#" in a comment is fine\nlocal s = "%d"')
    assert _FORBIDDEN[0][0].search(code)
    assert not _FORBIDDEN[1][0].search(code)


# -- fake WoW API -----------------------------------------------------------------------

lupa = pytest.importorskip("lupa.lua51")

FAKE_API = r"""
FAKE = { textures = {}, frames = {}, chat = {}, time = 100, version = "3.3.5",
         build = "12340", style = "51", unknown_events = {} }

local function noop() end

local function NewTexture()
    local t = { color = { 0, 0, 0, 0 } }
    function t:SetTexture(r, g, b, a) self.color = { r, g, b, a } end
    t.SetWidth, t.SetHeight, t.SetPoint = noop, noop, noop
    table.insert(FAKE.textures, t)
    return t
end

function CreateFrame(kind, name, parent)
    local f = { scripts = {}, events = {}, scale = 1 }
    function f:SetScript(k, fn) self.scripts[k] = fn end
    function f:RegisterEvent(e)
        if FAKE.unknown_events[e] then error("unknown event " .. e) end
        self.events[e] = true
    end
    function f:CreateTexture() return NewTexture() end
    function f:SetScale(s) self.scale = s end
    f.SetFrameStrata, f.SetWidth, f.SetHeight, f.SetPoint = noop, noop, noop, noop
    table.insert(FAKE.frames, f)
    return f
end

-- Call a handler the way the client does: 5.1 clients pass arguments,
-- 1.12.1 sets the globals `this`, `event` and `arg1`.
local function Call(f, script, e, a1)
    local fn = f.scripts[script]
    if not fn then return end
    if FAKE.style == "50" then
        this, event, arg1 = f, e, a1
        fn()
    elseif script == "OnUpdate" then
        fn(f, a1)
    else
        fn(f, e, a1)
    end
end

function FAKE.Tick(elapsed)
    FAKE.time = FAKE.time + elapsed
    for _, f in ipairs(FAKE.frames) do Call(f, "OnUpdate", nil, elapsed) end
end

function FAKE.Fire(e, a1)
    for _, f in ipairs(FAKE.frames) do
        if f.events[e] then Call(f, "OnEvent", e, a1) end
    end
end

function FAKE.Colors()
    local out = {}
    for i, t in ipairs(FAKE.textures) do out[i] = t.color end
    return out
end

UIParent = { GetEffectiveScale = function() return 0.9 end }
WorldMapFrame = { IsShown = function() return false end }
DEFAULT_CHAT_FRAME = { AddMessage = function(self, m) table.insert(FAKE.chat, m) end }
SlashCmdList = {}
BOOKTYPE_SPELL = "spell"

function GetCVar(k) if k == "gxResolution" then return "3440x1440" end end
function GetBuildInfo() return FAKE.version, FAKE.build end
function GetTime() return FAKE.time end
function getglobal(n) return _G[n] end
SetMapToCurrentZone = noop

ERR_OUT_OF_RANGE = "Out of range."
SPELL_FAILED_UNIT_NOT_INFRONT = "Target needs to be in front of you."
ERR_OUT_OF_MANA = "Not enough mana"

U = {
    player = { hp = 870, hpmax = 1000, mana = 400, manamax = 1000, ptype = 0, level = 12,
               combat = true, dead = false, ghost = false },
    target = { exists = true, hp = 55, hpmax = 100, level = 11, dead = false, tapped = true,
               tappedByPlayer = false, player = false, reaction = 2, class = "elite" },
}
function UnitHealth(u) return U[u].hp end
function UnitHealthMax(u) return U[u].hpmax end
function UnitMana(u) return U[u].mana end
function UnitManaMax(u) return U[u].manamax end
function UnitPowerType(u) return U[u].ptype end
function UnitLevel(u) return U[u].level end
function UnitAffectingCombat(u) return U[u].combat and 1 or nil end
function UnitIsDeadOrGhost(u) return (U[u].dead or U[u].ghost) and 1 or nil end
function UnitIsGhost(u) return U[u].ghost and 1 or nil end
function UnitExists(u) return U[u] and U[u].exists ~= false and 1 or nil end
function UnitIsDead(u) return U[u].dead and 1 or nil end
function UnitIsTapped(u) return U[u].tapped and 1 or nil end
function UnitIsTappedByPlayer(u) return U[u].tappedByPlayer and 1 or nil end
function UnitIsPlayer(u) return U[u].player and 1 or nil end
function UnitReaction(a, b) return U[b].reaction end
function UnitClassification(u) return U[u].class end
function GetPlayerMapPosition(u) return 0.4321, 0.8765 end
function GetRealZoneText() return "Elwynn Forest" end
function GetContainerNumSlots(bag) return 16 end
function GetContainerItemInfo(bag, slot) if slot <= 12 then return "icon" end end

-- Cooldowns: name -> { start, duration }.
CD = { ["Fireball"] = { 99, 8 }, ["Frost Nova"] = { 0, 0 }, ["Shoot"] = { 99.5, 1.5 } }
"""

# Functions only the 2.4.3 / 3.3.5a clients have.
MODERN_API = r"""
function UnitCastingInfo(u) if FAKE.casting then return "Fireball" end end
function UnitChannelInfo(u) return nil end
function GetSpellCooldown(name)
    local c = CD[name]
    if not c then return nil end
    return c[1], c[2], 1
end
function IsUsableSpell(name) return name ~= "Frost Nova" and 1 or nil end
function IsSpellInRange(name, unit) return 1 end
function GetContainerNumFreeSlots(bag) return 4 end
"""

WOTLK_API = r"""
function UnitPower(u) return U[u].mana end
function UnitPowerMax(u) return U[u].manamax end
function GetPlayerFacing() return math.pi / 2 end
WorldMapFrame.HookScript = function(self, k, fn) FAKE.mapHook = fn end
"""

# 1.12.1: GetSpellCooldown takes a spellbook index.
VANILLA_API = r"""
FAKE.style = "50"
FAKE.version = "1.12.1"
FAKE.build = "5875"
BOOK = { "Fireball", "Fireball", "Frost Nova", "Shoot" }
function GetSpellName(i, book) return BOOK[i] end
function GetSpellCooldown(i, book)
    local c = CD[BOOK[i]]
    return c[1], c[2], 1
end
function IsActionInRange(slot) return 0 end
"""

CLIENT_SETUP = {
    "wotlk": MODERN_API + WOTLK_API,
    "tbc": MODERN_API + 'FAKE.version = "2.4.3"\nFAKE.build = "8606"\n',
    "vanilla": VANILLA_API,
}

SPELLS = ["Fireball", "Frost Nova", "Shoot"]


def _bridge_cfg(client: str) -> BridgeConfig:
    return BridgeConfig(
        enabled=True,
        spells=SPELLS,
        gcd_spell="Shoot",
        range_action_slot=2 if client == "vanilla" else None,
    )


def load_addon(
    tmp_path: Path,
    client: str,
    selftest: bool = False,
    api_client: str | None = None,
    extra: str = "",
):
    """Install the addon for ``client`` and run it in a fake ``api_client`` world."""
    folder = install_addon.install(
        client,
        tmp_path,
        _bridge_cfg(client),
        zones={"Elwynn Forest": 12},
        selftest=selftest,
    )
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(FAKE_API)
    rt.execute(CLIENT_SETUP[api_client or client])
    rt.execute(extra)
    toc = (folder / "QuestCompleeterBridge.toc").read_text(encoding="utf-8")
    for line in toc.splitlines():
        if line and not line.startswith("##"):
            rt.execute((folder / line.replace("\\", "/")).read_text(encoding="utf-8"))
    return rt


def paint(rt) -> np.ndarray:
    colors = rt.globals().FAKE.Colors()
    blocks = []
    for i in range(1, len(colors) + 1):
        c = colors[i]
        blocks.append([round(c[k] * 63) for k in (1, 2, 3)])
    return render_strip(blocks, block_px=4, frame_size=(60, 200))


def tick_and_decode(rt, n: int = 2, spells=SPELLS):
    for _ in range(n):
        rt.globals().FAKE.Tick(0.05)
    return decode_strip(paint(rt), spell_names=spells)[0]


# -- end to end ---------------------------------------------------------------------------


def test_wotlk_record_round_trip(tmp_path: Path) -> None:
    rt = load_addon(tmp_path, "wotlk")
    assert rt.globals().QCB.BLOCKS == 26
    reading = tick_and_decode(rt)
    assert reading.status == "ok", reading.detail
    p = reading.player
    assert p.client == "wotlk" and p.counter == 2
    assert (p.hp_pct, p.power_pct, p.power_type, p.level) == (87, 40, "mana", 12)
    assert p.in_combat and not p.dead and p.casting is False and p.channeling is False
    t = p.target
    assert t is not None and t.hostile and t.tapped_by_other and not t.dead
    assert (t.hp_pct, t.level, t.classification) == (55, 11, "elite")
    assert p.in_range is True
    # Shoot: started 0.6 s before now (100.1) with a 1.5 s duration -> 0.9 s GCD.
    assert p.gcd_s == pytest.approx(0.9, abs=0.11)
    assert [s.cooldown_s for s in p.spells] == pytest.approx([6.9, 0.0, 0.9], abs=0.11)
    assert [s.usable for s in p.spells] == [True, False, True]
    assert p.map_x == pytest.approx(0.4321, abs=1e-5) and p.map_y == pytest.approx(0.8765, abs=1e-5)
    assert p.zone_id == 12
    assert p.facing == pytest.approx(math.pi / 2, abs=2e-3)
    assert p.free_bag_slots == 20 and p.ui_error is None


def test_tbc_has_no_facing(tmp_path: Path) -> None:
    rt = load_addon(tmp_path, "tbc")
    p = tick_and_decode(rt).player
    assert p is not None and p.client == "tbc"
    assert p.facing is None
    assert p.power_pct == 40 and p.casting is False and p.in_range is True
    assert [s.usable for s in p.spells] == [True, False, True]


def test_vanilla_with_global_handlers(tmp_path: Path) -> None:
    rt = load_addon(tmp_path, "vanilla")
    reading = tick_and_decode(rt)
    assert reading.status == "ok", reading.detail
    p = reading.player
    assert p.client == "vanilla" and p.hp_pct == 87 and p.power_pct == 40
    assert p.facing is None
    assert [s.usable for s in p.spells] == [None, None, None]
    assert [s.cooldown_s for s in p.spells] == pytest.approx([6.9, 0.0, 0.9], abs=0.11)
    assert p.in_range is False  # IsActionInRange(2) == 0
    assert p.free_bag_slots == 20  # counted slot by slot (no GetContainerNumFreeSlots)
    assert p.casting is False
    rt.globals().FAKE.Fire("SPELLCAST_START", "Fireball")
    assert tick_and_decode(rt).player.casting is True
    rt.globals().FAKE.Fire("SPELLCAST_STOP")
    assert tick_and_decode(rt).player.casting is False


def test_ui_error_event(tmp_path: Path) -> None:
    rt = load_addon(tmp_path, "wotlk")
    rt.globals().FAKE.Fire("UI_ERROR_MESSAGE", "Out of range.")
    p = tick_and_decode(rt).player
    assert (p.ui_error, p.ui_error_seq) == ("out_of_range", 1)
    rt.globals().FAKE.Fire("UI_ERROR_MESSAGE", "Something new")
    p = tick_and_decode(rt).player
    assert (p.ui_error, p.ui_error_seq) == ("other", 2)


def test_no_target(tmp_path: Path) -> None:
    rt = load_addon(tmp_path, "wotlk", extra="U.target.exists = false")
    p = tick_and_decode(rt).player
    assert p.target is None and p.target_available and p.in_range is False


def test_selftest_mode_and_slash_command(tmp_path: Path) -> None:
    rt = load_addon(tmp_path, "tbc", selftest=True)
    assert tick_and_decode(rt).status == "selftest_ok"
    rt.globals().SlashCmdList["QCB"]("selftest")
    assert tick_and_decode(rt).status == "ok"
    assert "tbc running" in list(rt.globals().FAKE.chat.values())[-1]


def test_wrong_client_paints_error(tmp_path: Path) -> None:
    rt = load_addon(tmp_path, "wotlk", api_client="tbc")
    reading = tick_and_decode(rt)
    assert reading.status == "addon_error" and "wrong client" in reading.detail


def test_lua_error_paints_error_and_reports_once(tmp_path: Path) -> None:
    rt = load_addon(tmp_path, "wotlk", extra="function UnitLevel() error('boom') end")
    reading = tick_and_decode(rt, n=3)
    assert reading.status == "addon_error" and "lua error" in reading.detail
    chat = list(rt.globals().FAKE.chat.values())
    assert len([m for m in chat if "boom" in m]) == 1


def test_unknown_events_do_not_break_loading(tmp_path: Path) -> None:
    extra = 'FAKE.unknown_events["DISPLAY_SIZE_CHANGED"] = true'
    rt = load_addon(tmp_path, "vanilla", extra=extra)
    assert tick_and_decode(rt).status == "ok"


def test_pixel_perfect_scale(tmp_path: Path) -> None:
    rt = load_addon(tmp_path, "wotlk")
    strip_frame = rt.globals().FAKE.frames[1]  # first frame created by Bridge.lua
    # effective scale * 1440 / 768 must be 1 px per unit.
    assert strip_frame.scale * 0.9 * 1440 / 768 == pytest.approx(1.0)


# -- install tool ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("client", "interface"), [("vanilla", 11200), ("tbc", 20400), ("wotlk", 30300)]
)
def test_install_layout(tmp_path: Path, client: str, interface: int) -> None:
    folder = install_addon.install(client, tmp_path, _bridge_cfg(client))
    toc = (folder / "QuestCompleeterBridge.toc").read_text(encoding="utf-8")
    assert f"## Interface: {interface}" in toc
    assert f"compat\\{client}.lua" in toc
    compat = sorted(p.name for p in (folder / "compat").iterdir())
    assert compat == [f"{client}.lua"]
    files = [line for line in toc.splitlines() if line and not line.startswith("##")]
    assert files[0] == "Config.lua" and files[-1] == "core\\Bridge.lua"
    for line in files:
        assert (folder / line.replace("\\", "/")).exists()


def test_install_replaces_previous_install(tmp_path: Path) -> None:
    install_addon.install("wotlk", tmp_path, _bridge_cfg("wotlk"))
    folder = install_addon.install("tbc", tmp_path, _bridge_cfg("tbc"))
    assert sorted(p.name for p in (folder / "compat").iterdir()) == ["tbc.lua"]


def test_install_rejects_missing_dir_and_unknown_client(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        install_addon.install("wotlk", tmp_path / "nope", _bridge_cfg("wotlk"))
    with pytest.raises(ValueError):
        install_addon.install("cata", tmp_path, _bridge_cfg("wotlk"))


def test_config_lua_escapes_and_defaults(tmp_path: Path) -> None:
    cfg = BridgeConfig(spells=['Wrath "of" \\ Tests'], gcd_spell=None)
    text = install_addon.config_lua("tbc", cfg, {"Zone \"A\"": 3}, selftest=False)
    rt = lupa.LuaRuntime()
    rt.execute(text)
    conf = rt.globals().QCB_Config
    assert conf.spells[1] == 'Wrath "of" \\ Tests'
    assert conf.range_spell == conf.spells[1]  # defaults to the first spell (tbc/wotlk)
    assert conf.zones['Zone "A"'] == 3
    assert conf.gcd_spell is None
