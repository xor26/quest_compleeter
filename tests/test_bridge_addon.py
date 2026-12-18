"""The bridge addon's Lua, run against a fake 12.x API and decoded by Python.

Runs the real addon files under Lua 5.1 (lupa) with a fake of the modern
client's API, including secret values. The painted textures are rendered into
a frame and decoded with ``wowbot.perception.bridge``, so the Lua encoder and
the Python decoder are checked against each other, not each against its own
idea of the format.
"""

from __future__ import annotations

import math
import re
import sys
from pathlib import Path

import numpy as np
import pytest

from wowbot.config import BridgeConfig
from wowbot.perception.bridge import BLOCKS, decode_strip, render_pixels

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "addon" / "QuestCompleeterBridge"
LUA_FILES = sorted(ADDON.rglob("*.lua"))

sys.path.insert(0, str(ROOT / "tools"))
import install_addon

# -- lint ------------------------------------------------------------------------------

# Health and power are secret on 12.x: they reach the strip only through the
# vitals colour curves, never through these calls.
_FORBIDDEN = [
    (re.compile(r"\bUnitHealth\s*\("), "UnitHealth (secret; use the vitals curves)"),
    (re.compile(r"\bUnitHealthMax\s*\("), "UnitHealthMax (secret; use the vitals curves)"),
    (re.compile(r"\bUnitPower\s*\("), "UnitPower (secret; use the vitals curves)"),
    (re.compile(r"\bUnitPowerMax\s*\("), "UnitPowerMax (secret; use the vitals curves)"),
    (re.compile(r":SetTexture\s*\("), "SetTexture does not paint colours on 12.x"),
    (re.compile(r"\bgetglobal\b"), "getglobal is gone on 12.x (use _G)"),
]


def _strip_strings_and_comments(src: str) -> str:
    src = re.sub(r"--\[\[.*?\]\]", "", src, flags=re.DOTALL)
    src = re.sub(r"--[^\n]*", "", src)
    src = re.sub(r'"(?:\\.|[^"\\])*"', '""', src)
    return re.sub(r"'(?:\\.|[^'\\])*'", "''", src)


def test_addon_files() -> None:
    assert [p.name for p in LUA_FILES] == sorted(install_addon.LUA_FILES)


@pytest.mark.parametrize("path", LUA_FILES, ids=lambda p: p.name)
def test_lua_lint(path: Path) -> None:
    code = _strip_strings_and_comments(path.read_text(encoding="utf-8"))
    for lineno, line in enumerate(code.splitlines(), 1):
        for pattern, why in _FORBIDDEN:
            assert not pattern.search(line), f"{path.name}:{lineno}: {why}: {line.strip()}"


def test_lint_catches_forbidden_code() -> None:
    code = _strip_strings_and_comments(
        'local h = UnitHealth("player") -- UnitPower("player") in a comment is fine\n'
        'local s = "UnitPowerMax(x)"\nlocal p = UnitHealthPercent("player")'
    )
    hits = [why for pattern, why in _FORBIDDEN if pattern.search(code)]
    assert hits == ["UnitHealth (secret; use the vitals curves)"]


# -- fake 12.x API ---------------------------------------------------------------------

lupa = pytest.importorskip("lupa.lua51")

# A secret is a table marked __secret whose arithmetic and ordering raise, as
# tainted code on the real client does. Boolean tests cannot be trapped in
# plain Lua, so those are only covered by review and the in-game check.
FAKE_API = r"""
FAKE = { textures = {}, frames = {}, chat = {}, time = 100, version = "12.0.5",
         build = "61000", unknown_events = {} }
FAKE.secret = false        -- in combat: health and power become secret
FAKE.scale = 100           -- range of UnitHealthPercent / UnitPowerPercent
FAKE.no_mana_in_form = false
FAKE.secret_target_level = false

local function noop() end

function FAKE.Unwrap(v)
    if type(v) == "table" and v.__secret then return v.value end
    return v
end

local function NewTexture()
    local t = { color = { 0, 0, 0, 0 }, vertex = { 1, 1, 1 } }
    function t:SetColorTexture(r, g, b, a) self.color = { r, g, b, a } end
    function t:SetVertexColor(r, g, b)
        self.vertex = { FAKE.Unwrap(r), FAKE.Unwrap(g), FAKE.Unwrap(b) }
    end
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

function FAKE.Tick(elapsed)
    FAKE.time = FAKE.time + elapsed
    for _, f in ipairs(FAKE.frames) do
        if f.scripts.OnUpdate then f.scripts.OnUpdate(f, elapsed) end
    end
end

function FAKE.Fire(e, a1, a2)
    for _, f in ipairs(FAKE.frames) do
        if f.events[e] and f.scripts.OnEvent then f.scripts.OnEvent(f, e, a1, a2) end
    end
end

-- What is on screen: texture colour times vertex colour.
function FAKE.Colors()
    local out = {}
    for i, t in ipairs(FAKE.textures) do
        local c, v = t.color, t.vertex
        out[i] = { c[1] * v[1], c[2] * v[2], c[3] * v[3], c[4] }
    end
    return out
end

UIParent = { GetEffectiveScale = function() return 0.9 end }
DEFAULT_CHAT_FRAME = { AddMessage = function(self, m) table.insert(FAKE.chat, m) end }
SlashCmdList = {}

function GetBuildInfo() return FAKE.version, FAKE.build end
function GetTime() return FAKE.time end
function GetPhysicalScreenSize() return 3440, 1440 end
function GetRealZoneText() return "Elwynn Forest" end

ERR_OUT_OF_RANGE = "Out of range."
SPELL_FAILED_UNIT_NOT_INFRONT = "Target needs to be in front of you."
ERR_OUT_OF_MANA = "Not enough mana"

local SecretMeta = {}
local function boom() error("attempt to use a secret value") end
SecretMeta.__add, SecretMeta.__sub, SecretMeta.__mul, SecretMeta.__div = boom, boom, boom, boom
SecretMeta.__lt, SecretMeta.__le, SecretMeta.__unm, SecretMeta.__concat = boom, boom, boom, boom
local function Secret(v)
    if not FAKE.secret then return v end
    return setmetatable({ __secret = true, value = v }, SecretMeta)
end
function issecretvalue(v) return type(v) == "table" and v.__secret == true end
local plainToNumber = tonumber
function tonumber(v, base)  -- a secret stays secret (it is still a number)
    if issecretvalue(v) then return v end
    return plainToNumber(v, base)
end

Enum = { PowerType = { Mana = 0, Rage = 1, Energy = 3 }, LuaCurveType = { Linear = 0 } }
function CreateColor(r, g, b, a)
    return { r = r, g = g, b = b, a = a,
             GetRGB = function(self) return Secret(self.r), Secret(self.g), Secret(self.b) end }
end
C_CurveUtil = {}
function C_CurveUtil.CreateColorCurve()
    local c = { points = {} }
    function c:SetType(t) self.type = t end
    function c:AddPoint(x, color) table.insert(self.points, { x = x, c = color }) end
    function c:Evaluate(x)
        x = FAKE.Unwrap(x)
        local p0, p1 = self.points[1], self.points[2]
        local t = (x - p0.x) / (p1.x - p0.x)
        if t < 0 then t = 0 elseif t > 1 then t = 1 end
        local function mix(k) return p0.c[k] + (p1.c[k] - p0.c[k]) * t end
        return CreateColor(mix("r"), mix("g"), mix("b"), 1)
    end
    return c
end

U = {
    player = { hp = 870, hpmax = 1000, ptype = 0, level = 12, combat = true, dead = false,
               ghost = false, form = nil,
               power = { [0] = { 400, 1000 }, [1] = { 30, 100 }, [3] = { 75, 100 } } },
    target = { exists = true, hp = 55, hpmax = 100, level = 11, dead = false, tapped = true,
               tappedByPlayer = false, player = false, reaction = 2, class = "elite" },
}
function UnitHealth(u) return Secret(U[u].hp) end
function UnitHealthMax(u) return Secret(U[u].hpmax) end
function UnitPower(u, t) return Secret(U[u].power[t or U[u].ptype][1]) end
function UnitPowerMax(u, t) return Secret(U[u].power[t or U[u].ptype][2]) end
function UnitHealthPercent(u, usePredicted, curve)
    local pct = U[u].hp / U[u].hpmax * FAKE.scale
    if curve then return curve:Evaluate(Secret(pct)) end
    return Secret(pct)
end
function UnitPowerPercent(u, ptype, unmodified, curve)
    ptype = ptype or U[u].ptype
    if FAKE.no_mana_in_form and ptype == 0 and U[u].ptype ~= 0 then return nil end
    local p = U[u].power[ptype]
    local pct = p[1] / p[2] * FAKE.scale
    if curve then return curve:Evaluate(Secret(pct)) end
    return Secret(pct)
end
function UnitPowerType(u) return U[u].ptype end
function UnitLevel(u)
    if u == "target" and FAKE.secret_target_level then
        return setmetatable({ __secret = true, value = U[u].level }, SecretMeta)
    end
    return U[u].level
end
function UnitAffectingCombat(u) return U[u].combat end
function UnitIsDeadOrGhost(u) return U[u].dead or U[u].ghost end
function UnitIsGhost(u) return U[u].ghost end
function UnitExists(u) return U[u] ~= nil and U[u].exists ~= false end
function UnitIsDead(u) return U[u].dead end
function UnitIsTapDenied(u) return U[u].tapped and not U[u].tappedByPlayer end
function UnitIsPlayer(u) return U[u].player end
function UnitReaction(a, b) return U[b].reaction end
function UnitClassification(u) return U[u].class end
function GetShapeshiftFormID() return U.player.form end
function UnitCastingInfo(u) if FAKE.casting then return "Wrath" end end
function UnitChannelInfo(u) return nil end
function GetPlayerFacing() return math.pi / 2 end

-- Cooldowns: name -> { start, duration }.
CD = { ["Wrath"] = { 99, 8 }, ["Moonfire"] = { 0, 0 }, ["Rejuvenation"] = { 99.5, 1.5 } }
C_Spell = {}
function C_Spell.GetSpellCooldown(name)
    local c = CD[name]
    if not c then return nil end
    return { startTime = c[1], duration = c[2], isEnabled = true, modRate = 1 }
end
function C_Spell.IsSpellUsable(name) return name ~= "Moonfire" end
function C_Spell.IsSpellInRange(name, unit) return true end
C_Map = {}
function C_Map.GetBestMapForUnit(u) return 1429 end
function C_Map.GetPlayerMapPosition(map, u)
    return { GetXY = function(self) return 0.4321, 0.8765 end }
end
C_Container = {}
function C_Container.GetContainerNumFreeSlots(bag) return 4, 0 end
"""

SPELLS = ["Wrath", "Moonfire", "Rejuvenation"]


def _bridge_cfg(curve_full_scale: int = 100) -> BridgeConfig:
    return BridgeConfig(
        enabled=True, spells=SPELLS, gcd_spell="Rejuvenation", curve_full_scale=curve_full_scale
    )


def load_addon(tmp_path: Path, selftest: bool = False, extra: str = "", curve_full_scale=100):
    """Install the addon and run it in the fake 12.x world (``extra`` runs first)."""
    folder = install_addon.install(
        tmp_path,
        _bridge_cfg(curve_full_scale),
        interface=120005,
        selftest=selftest,
    )
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(FAKE_API)
    rt.execute(extra)
    toc = (folder / "QuestCompleeterBridge.toc").read_text(encoding="utf-8")
    for line in toc.splitlines():
        if line and not line.startswith("##"):
            rt.execute((folder / line).read_text(encoding="utf-8"))
    return rt


def paint(rt) -> np.ndarray:
    """Render the fake textures as 8-bit screen pixels, as the capture sees them."""
    colors = rt.globals().FAKE.Colors()
    pixels = []
    for i in range(1, len(colors) + 1):
        c = colors[i]
        pixels.append([round(c[k] * 255) for k in (1, 2, 3)])
    return render_pixels(pixels, block_px=4, frame_size=(60, 200))


def tick_and_decode(rt, n: int = 2, spells=SPELLS):
    for _ in range(n):
        rt.globals().FAKE.Tick(0.05)
    return decode_strip(paint(rt), spell_names=spells)[0]


def _vitals(p):
    return (p.hp_pct, p.mana_pct, p.power_pct, p.target.hp_pct if p.target else None)


def _last_chat(rt) -> str:
    return list(rt.globals().FAKE.chat.values())[-1]


# -- end to end ---------------------------------------------------------------------------


def test_round_trip_out_of_combat(tmp_path: Path) -> None:
    rt = load_addon(tmp_path)
    assert rt.globals().QCB.BLOCKS == BLOCKS == 27
    reading = tick_and_decode(rt)
    assert reading.status == "ok", reading.detail
    p = reading.player
    assert p.counter == 2 and p.form == "caster" and p.power_type == "mana"
    assert _vitals(p) == pytest.approx((87, 40, 40, 55), abs=0.4)
    assert p.level == 12 and p.in_combat and not p.dead and p.casting is False
    t = p.target
    assert t.hostile and t.tapped_by_other and not t.dead
    assert (t.level, t.classification) == (11, "elite")
    assert p.in_range is True
    # Rejuvenation: started 0.6 s before now (100.1) with a 1.5 s duration -> 0.9 s GCD.
    assert p.gcd_s == pytest.approx(0.9, abs=0.11)
    assert [s.cooldown_s for s in p.spells] == pytest.approx([6.9, 0.0, 0.9], abs=0.11)
    assert [s.usable for s in p.spells] == [True, False, True]
    assert p.map_x == pytest.approx(0.4321, abs=1e-5) and p.map_y == pytest.approx(0.8765, abs=1e-5)
    assert p.map_id == 1429
    assert p.facing == pytest.approx(math.pi / 2, abs=2e-3)
    assert p.free_bag_slots == 20 and p.ui_error is None


def test_in_combat_with_secret_values(tmp_path: Path) -> None:
    rt = load_addon(tmp_path, extra="FAKE.secret = true")
    reading = tick_and_decode(rt)
    assert reading.status == "ok", reading.detail
    assert _vitals(reading.player) == pytest.approx((87, 40, 40, 55), abs=0.4)
    rt.execute("U.player.hp = 123; U.target.hp = 7")
    assert _vitals(tick_and_decode(rt).player) == pytest.approx((12.3, 40, 40, 7), abs=0.4)


def test_fake_secrets_bite(tmp_path: Path) -> None:
    """The fake must bite: arithmetic on health in combat raises, as the lint assumes."""
    rt = load_addon(tmp_path, extra="FAKE.secret = true")
    ok = rt.execute("return pcall(function() return UnitHealth('player') / 2 end)")
    assert ok[0] is False


@pytest.mark.parametrize(
    ("form", "ptype", "name", "power", "value"),
    [(1, 3, "cat", "energy", 75), (5, 1, "bear", "rage", 30)],
)
def test_druid_forms(tmp_path: Path, form, ptype, name, power, value) -> None:
    extra = f"FAKE.secret = true; U.player.form = {form}; U.player.ptype = {ptype}"
    p = tick_and_decode(load_addon(tmp_path, extra=extra)).player
    assert (p.form, p.power_type) == (name, power)
    assert p.power_pct == pytest.approx(value, abs=0.4)
    assert p.mana_pct == pytest.approx(40, abs=0.4)
    assert p.hp_pct == pytest.approx(87, abs=0.4)


def test_form_unavailable_without_api(tmp_path: Path) -> None:
    p = tick_and_decode(load_addon(tmp_path, extra="GetShapeshiftFormID = nil")).player
    assert p.form is None and p.power_type == "mana"


def test_mana_missing_in_form_is_unset_not_zero(tmp_path: Path) -> None:
    extra = "FAKE.no_mana_in_form = true; U.player.form = 1; U.player.ptype = 3"
    rt = load_addon(tmp_path, extra=extra)
    p = tick_and_decode(rt).player
    assert p.mana_pct is None and p.power_pct == pytest.approx(75, abs=0.4)
    rt.globals().SlashCmdList["QCB"]("")
    assert "vitals error" in _last_chat(rt)


def test_no_target(tmp_path: Path) -> None:
    rt = load_addon(tmp_path, extra="FAKE.secret = true; U.target.exists = false")
    p = tick_and_decode(rt).player
    assert p.target is None and p.target_available and p.in_range is False
    assert p.hp_pct == pytest.approx(87, abs=0.4)


def test_secret_target_field_makes_target_unavailable(tmp_path: Path) -> None:
    rt = load_addon(tmp_path, extra="FAKE.secret_target_level = true")
    p = tick_and_decode(rt).player
    assert p.target is None and not p.target_available
    assert p.hp_pct == pytest.approx(87, abs=0.4)


def test_curve_full_scale_one(tmp_path: Path) -> None:
    rt = load_addon(tmp_path, extra="FAKE.scale = 1; FAKE.secret = true", curve_full_scale=1)
    assert _vitals(tick_and_decode(rt).player) == pytest.approx((87, 40, 40, 55), abs=0.4)


def test_ui_error_event(tmp_path: Path) -> None:
    rt = load_addon(tmp_path)
    rt.globals().FAKE.Fire("UI_ERROR_MESSAGE", 51, "Out of range.")
    p = tick_and_decode(rt).player
    assert (p.ui_error, p.ui_error_seq) == ("out_of_range", 1)
    rt.globals().FAKE.Fire("UI_ERROR_MESSAGE", 52, "Something new")
    p = tick_and_decode(rt).player
    assert (p.ui_error, p.ui_error_seq) == ("other", 2)


def test_selftest_mode_and_slash_command(tmp_path: Path) -> None:
    rt = load_addon(tmp_path, selftest=True)
    assert tick_and_decode(rt).status == "selftest_ok"
    rt.globals().SlashCmdList["QCB"]("selftest")
    assert tick_and_decode(rt).status == "ok"
    note = _last_chat(rt)
    assert "running" in note and "27 blocks" in note and "hp raw 87" in note


def test_old_client_paints_error(tmp_path: Path) -> None:
    rt = load_addon(tmp_path, extra='FAKE.version = "3.3.5"')
    reading = tick_and_decode(rt)
    assert reading.status == "addon_error" and "12.x" in reading.detail


def test_lua_error_paints_error_and_reports_once(tmp_path: Path) -> None:
    rt = load_addon(tmp_path, extra="function UnitLevel() error('boom') end")
    reading = tick_and_decode(rt, n=3)
    assert reading.status == "addon_error" and "lua error" in reading.detail
    chat = list(rt.globals().FAKE.chat.values())
    assert len([m for m in chat if "boom" in m]) == 1


def test_unknown_events_do_not_break_loading(tmp_path: Path) -> None:
    rt = load_addon(tmp_path, extra='FAKE.unknown_events["DISPLAY_SIZE_CHANGED"] = true')
    assert tick_and_decode(rt).status == "ok"


def test_pixel_perfect_scale(tmp_path: Path) -> None:
    rt = load_addon(tmp_path)
    strip_frame = rt.globals().FAKE.frames[1]  # first frame created by Bridge.lua
    # effective scale * 1440 / 768 must be 1 px per unit.
    assert strip_frame.scale * 0.9 * 1440 / 768 == pytest.approx(1.0)


# -- install tool ------------------------------------------------------------------------


def test_install_layout(tmp_path: Path) -> None:
    folder = install_addon.install(tmp_path, _bridge_cfg(), interface=120005)
    toc = (folder / "QuestCompleeterBridge.toc").read_text(encoding="utf-8")
    assert "## Interface: 120005" in toc
    files = [line for line in toc.splitlines() if line and not line.startswith("##")]
    assert files == ["Config.lua", "Encoder.lua", "Readers.lua", "Vitals.lua", "Bridge.lua"]
    assert sorted(p.name for p in folder.iterdir()) == sorted(
        [*files, "QuestCompleeterBridge.toc"]
    )
    assert "curve_full_scale = 100" in (folder / "Config.lua").read_text(encoding="utf-8")


def test_install_replaces_an_older_install(tmp_path: Path) -> None:
    old = tmp_path / "QuestCompleeterBridge"
    (old / "compat").mkdir(parents=True)
    (old / "compat" / "wotlk.lua").write_text("-- old", encoding="utf-8")
    folder = install_addon.install(tmp_path, _bridge_cfg(), interface=120005)
    assert not (folder / "compat").exists()


def test_install_needs_interface_and_dir(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Interface"):
        install_addon.install(tmp_path, _bridge_cfg(), interface=None)
    with pytest.raises(FileNotFoundError):
        install_addon.install(tmp_path / "nope", _bridge_cfg(), interface=120005)


def test_config_lua_escapes_and_defaults() -> None:
    cfg = BridgeConfig(spells=['Wrath "of" \\ Tests'], gcd_spell=None)
    text = install_addon.config_lua(cfg, selftest=False)
    rt = lupa.LuaRuntime()
    rt.execute(text)
    conf = rt.globals().QCB_Config
    assert conf.spells[1] == 'Wrath "of" \\ Tests'
    assert conf.range_spell == conf.spells[1]  # defaults to the first spell
    assert conf.zones is None  # no zone table: the bridge sends the map id
    assert conf.gcd_spell is None


def test_map_id_only_with_position(tmp_path: Path) -> None:
    # In an instance the client gives no position: neither it nor the map id is sent.
    rt = load_addon(tmp_path, extra="function C_Map.GetPlayerMapPosition(map, u) return nil end")
    p = tick_and_decode(rt).player
    assert p.map_x is None and p.map_y is None and p.map_id is None
