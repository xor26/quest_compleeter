-- QuestCompleeterBridge: modern 12.x client overrides (operator's own server).
-- Lua 5.1. Kept in the common subset like the other files, except that this
-- file may use SetColorTexture and the C_* namespaces.
--
-- On 12.x, health and power are secret values: tainted code may pass them to
-- widgets but not do arithmetic, comparisons or boolean tests on them. Every
-- reader here checks with issecretvalue before touching a value and reports
-- the field unavailable when it is secret. HP, mana, current power and target
-- HP are painted as record v2 vitals blocks through colour curves, so the
-- addon never sees those numbers (format: addon/README.md, Record v2).

local QCB = QCB
local Read = QCB.Read
local Compat = QCB.Compat
QCB.CLIENT_ID = 4
QCB.CLIENT_NAME = "modern"
QCB.VERSION_PREFIX = "12."
QCB.RECORD_VERSION = 2
QCB.PAYLOAD_LEN = 62
QCB.VITALS = 4

local function Config()
    return QCB_Config or {}
end

local function Secret(v)
    if issecretvalue and issecretvalue(v) then
        return true
    end
    return false
end
QCB.Secret = Secret

-- The value, or nil when it is secret.
local function Plain(v)
    if Secret(v) then
        return nil
    end
    return v
end
QCB.Plain = Plain

if not getglobal then
    getglobal = function(name)
        return _G[name]
    end
end

-- -- painting and scale ----------------------------------------------------------------

function QCB.PaintBlock(texture, r, g, b)
    texture:SetColorTexture(r, g, b, 1)
    texture:SetVertexColor(1, 1, 1)
end

function QCB.ScreenHeight()
    if GetPhysicalScreenSize then
        local _, h = GetPhysicalScreenSize()
        if h and h > 0 then
            return h
        end
    end
    return nil
end

-- 12.x passes UI_ERROR_MESSAGE as (errorType, message).
function Compat.OnEvent(frame, fn)
    frame:SetScript("OnEvent", function(self, e, a1, a2)
        if e == "UI_ERROR_MESSAGE" and type(a1) == "number" then
            a1 = a2
        end
        fn(e, a1)
    end)
end

-- -- player -------------------------------------------------------------------------------

-- HP % is reserved (0) in record v2: it comes from vitals slot 0. Level and
-- flags have no availability bit: a secret one reads as 0 / false.
function Read.Player()
    local level = Plain(UnitLevel("player")) or 0
    local combat = Plain(UnitAffectingCombat("player")) and true or false
    local ghost = Plain(UnitIsGhost("player")) and true or false
    local dead = (Plain(UnitIsDeadOrGhost("player")) and true or false) and not ghost
    return 0, level, combat, dead, ghost
end

-- Power % is reserved (0) in record v2; the power type says what vitals slot 2 holds.
function Read.Power()
    local powerType = Plain(UnitPowerType("player"))
    if powerType == nil then
        return nil
    end
    return 0, powerType
end

function Read.Casting()
    if not UnitCastingInfo then
        return nil
    end
    local cast = UnitCastingInfo("player")
    local channel = nil
    if UnitChannelInfo then
        channel = UnitChannelInfo("player")
    end
    if Secret(cast) or Secret(channel) then
        return nil
    end
    return cast ~= nil, channel ~= nil
end

function Read.Form()
    if not GetShapeshiftFormID then
        return nil
    end
    local id = GetShapeshiftFormID()
    if Secret(id) then
        return nil
    end
    return id or 0
end

-- -- target -------------------------------------------------------------------------------

local CLASSIFICATION = { normal = 0, elite = 1, rareelite = 2, worldboss = 3, rare = 4, trivial = 5 }

-- Any secret target field makes the whole target block unavailable.
function Read.Target()
    local exists = UnitExists("target")
    if Secret(exists) then
        return nil
    end
    if not exists then
        return false
    end
    local dead = UnitIsDead("target")
    local tapped = nil
    if UnitIsTapDenied then
        tapped = UnitIsTapDenied("target")
    end
    local isPlayer = UnitIsPlayer("target")
    local reaction = UnitReaction("player", "target")
    local level = UnitLevel("target")
    local class = UnitClassification("target")
    if Secret(dead) or Secret(tapped) or Secret(isPlayer) or Secret(reaction)
        or Secret(level) or Secret(class) then
        return nil
    end
    local levelCode = 0
    if level == -1 then
        levelCode = 1
    elseif level and level > 0 then
        levelCode = level + 1
    end
    return true, dead and true or false, tapped and true or false, isPlayer and true or false,
        reaction or 0, 0, levelCode, CLASSIFICATION[class or "normal"] or 0
end

-- -- spells ---------------------------------------------------------------------------------

function Read.SpellCooldown(name)
    if not name or not C_Spell or not C_Spell.GetSpellCooldown then
        return nil
    end
    local info = C_Spell.GetSpellCooldown(name)
    if Secret(info) or info == nil then
        return nil
    end
    local start, duration = info.startTime, info.duration
    if Secret(start) or Secret(duration) then
        return nil
    end
    local usable = nil
    if C_Spell.IsSpellUsable then
        local u = C_Spell.IsSpellUsable(name)
        if not Secret(u) then
            usable = u and true or false
        end
    end
    return QCB.Remaining(start, duration), usable
end

function Read.InRange()
    local name = Config().range_spell
    if not name or not C_Spell or not C_Spell.IsSpellInRange then
        return nil
    end
    local exists = UnitExists("target")
    if Secret(exists) then
        return nil
    end
    if not exists then
        return false
    end
    local r = C_Spell.IsSpellInRange(name, "target")
    if Secret(r) or r == nil then
        return nil
    end
    return r and true or false
end

-- -- position and bags ----------------------------------------------------------------------

function QCB.RefreshMap()
end

function Read.Position()
    if not C_Map or not C_Map.GetBestMapForUnit then
        return nil
    end
    local map = C_Map.GetBestMapForUnit("player")
    if Secret(map) or map == nil then
        return nil
    end
    local pos = C_Map.GetPlayerMapPosition(map, "player")
    if Secret(pos) or pos == nil then
        return nil
    end
    local x, y = pos:GetXY()
    if Secret(x) or Secret(y) or not x or not y or (x == 0 and y == 0) then
        return nil
    end
    return x, y
end

function Read.Facing()
    if not GetPlayerFacing then
        return nil
    end
    return Plain(GetPlayerFacing())
end

function Read.FreeBagSlots()
    if not C_Container or not C_Container.GetContainerNumFreeSlots then
        return nil
    end
    local free = 0
    local bag = 0
    while bag <= 4 do
        local n = C_Container.GetContainerNumFreeSlots(bag)
        if Secret(n) then
            return nil
        end
        free = free + (n or 0)
        bag = bag + 1
    end
    return free
end

-- -- vitals ------------------------------------------------------------------------------------

local MARKERS = { 48, 112, 176, 240 }
local SELFTEST = { 0, 0.2, 0.6, 1 } -- fraction of full scale per slot
local curves = nil
local vitalsError = nil

local function FullScale()
    return Config().curve_full_scale or 100
end

-- Slot i: x = 0 -> (0, 1, marker), x = full scale -> (1, 0, marker), linear.
local function Curves()
    if curves then
        return curves
    end
    local made = {}
    local i = 1
    while i <= 4 do
        local m = MARKERS[i] / 255
        local c = C_CurveUtil.CreateColorCurve()
        if c.SetType and Enum and Enum.LuaCurveType then
            c:SetType(Enum.LuaCurveType.Linear)
        end
        c:AddPoint(0, CreateColor(0, 1, m, 1))
        c:AddPoint(FullScale(), CreateColor(1, 0, m, 1))
        made[i] = c
        i = i + 1
    end
    curves = made
    return curves
end

local function PaintBlack(texture)
    texture:SetColorTexture(1, 1, 1, 1)
    texture:SetVertexColor(0, 0, 0)
end

-- Paint the colour `get()` returns; black (unavailable) if anything fails.
-- The colour may be secret, so it is never tested, only passed on.
local function PaintSlot(texture, get)
    local ok, err = pcall(function()
        local color = get()
        texture:SetColorTexture(1, 1, 1, 1)
        texture:SetVertexColor(color:GetRGB())
    end)
    if not ok then
        vitalsError = tostring(err)
        PaintBlack(texture)
    end
end

local function ManaType()
    if Enum and Enum.PowerType and Enum.PowerType.Mana then
        return Enum.PowerType.Mana
    end
    return 0
end

function QCB.PaintVitals(textures, first, selftest)
    local c = Curves()
    if selftest then
        local i = 1
        while i <= 4 do
            local curve, x = c[i], SELFTEST[i] * FullScale()
            PaintSlot(textures[first + i], function() return curve:Evaluate(x) end)
            i = i + 1
        end
        return
    end
    PaintSlot(textures[first + 1], function()
        return UnitHealthPercent("player", false, c[1])
    end)
    PaintSlot(textures[first + 2], function()
        return UnitPowerPercent("player", ManaType(), false, c[2])
    end)
    local powerType = Plain(UnitPowerType("player"))
    if powerType == nil then
        PaintBlack(textures[first + 3])
    else
        PaintSlot(textures[first + 3], function()
            return UnitPowerPercent("player", powerType, false, c[3])
        end)
    end
    local exists = Plain(UnitExists("target"))
    if exists then
        PaintSlot(textures[first + 4], function()
            return UnitHealthPercent("target", false, c[4])
        end)
    else
        PaintBlack(textures[first + 4])
    end
end

-- Appended to /qcb: the raw player HP % (to check curve_full_scale) and the
-- last vitals error, if any.
function QCB.StatusNote()
    local note = ", hp raw secret"
    if UnitHealthPercent then
        local ok, v = pcall(UnitHealthPercent, "player")
        if ok and not Secret(v) and v ~= nil then
            note = ", hp raw " .. tostring(v)
        end
    end
    note = note .. ", full scale " .. FullScale()
    if vitalsError then
        note = note .. ", vitals error: " .. vitalsError
    end
    return note
end
