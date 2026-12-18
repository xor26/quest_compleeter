-- QuestCompleeterBridge: state readers for the 12.x client.
--
-- Health and power are secret values on 12.x: tainted code may pass them to
-- widgets but not do arithmetic, comparisons or boolean tests on them. Every
-- reader checks with issecretvalue before touching a value and returns nil
-- (unavailable) when it is secret. Health and power themselves are never read
-- here: they are painted through colour curves (Vitals.lua).

local QCB = QCB
QCB.Read = {}
local Read = QCB.Read

local function Config()
    return QCB_Config or {}
end

local function Secret(v)
    return issecretvalue ~= nil and issecretvalue(v) and true or false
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

-- -- player -------------------------------------------------------------------

-- Level and flags have no availability bit: a secret one reads as 0 / false.
function Read.Player()
    local level = Plain(UnitLevel("player")) or 0
    local combat = Plain(UnitAffectingCombat("player")) and true or false
    local ghost = Plain(UnitIsGhost("player")) and true or false
    local dead = (Plain(UnitIsDeadOrGhost("player")) and true or false) and not ghost
    return level, combat, dead, ghost
end

-- The power type says what vitals slot 2 holds.
function Read.PowerType()
    return Plain(UnitPowerType("player"))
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

-- -- target -------------------------------------------------------------------

local CLASSIFICATION = { normal = 0, elite = 1, rareelite = 2, worldboss = 3, rare = 4, trivial = 5 }

-- Returns nil (unavailable), false (no target), or
-- true, dead, tapped, isPlayer, reaction, levelCode, classification.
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
    -- No `x and f() or nil` on values that may be secret: `or` tests them.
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
        reaction or 0, levelCode, CLASSIFICATION[class or "normal"] or 0
end

-- -- spells -------------------------------------------------------------------

-- Remaining seconds of a (start, duration) cooldown pair.
function QCB.Remaining(start, duration)
    if not start or not duration or start <= 0 or duration <= 0 then
        return 0
    end
    return math.max(0, start + duration - GetTime())
end

-- Remaining cooldown and usability of a spell by name; nil when unknown or secret.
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

-- GCD from the configured reference spell: a cooldown of at most 1.5 s on a
-- spell with no cooldown of its own is the global cooldown.
function Read.Gcd()
    local name = Config().gcd_spell
    if not name then
        return nil
    end
    local left = Read.SpellCooldown(name)
    if left == nil then
        return nil
    end
    if left > 1.5 then
        return 0
    end
    return left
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

-- -- position -------------------------------------------------------------------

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

function Read.Zone()
    local zones = Config().zones
    if not zones then
        return nil
    end
    local name = GetRealZoneText and GetRealZoneText()
    if Secret(name) or not name or name == "" then
        return 0
    end
    return zones[name] or 0
end

function Read.Facing()
    if not GetPlayerFacing then
        return nil
    end
    return Plain(GetPlayerFacing())
end

-- -- bags ---------------------------------------------------------------------

function Read.FreeBagSlots()
    if not C_Container or not C_Container.GetContainerNumFreeSlots then
        return nil
    end
    local free = 0
    for bag = 0, 4 do
        local n = C_Container.GetContainerNumFreeSlots(bag)
        if Secret(n) then
            return nil
        end
        free = free + (n or 0)
    end
    return free
end

-- -- UI errors ------------------------------------------------------------------

-- Global string names per error code; names the client lacks are skipped.
local ERROR_NAMES = {
    { 1, "ERR_BADATTACKFACING" }, { 1, "SPELL_FAILED_UNIT_NOT_INFRONT" },
    { 1, "SPELL_FAILED_NOT_INFRONT" },
    { 2, "ERR_OUT_OF_RANGE" }, { 2, "SPELL_FAILED_OUT_OF_RANGE" }, { 2, "ERR_BADATTACKPOS" },
    { 3, "SPELL_FAILED_LINE_OF_SIGHT" },
    { 4, "ERR_OUT_OF_MANA" }, { 4, "ERR_OUT_OF_RAGE" }, { 4, "ERR_OUT_OF_ENERGY" },
    { 4, "ERR_OUT_OF_FOCUS" }, { 4, "ERR_OUT_OF_RUNIC_POWER" }, { 4, "SPELL_FAILED_NO_POWER" },
    { 5, "SPELL_FAILED_MOVING" },
    { 6, "ERR_INV_FULL" }, { 6, "ERR_BAG_FULL" },
    { 7, "SPELL_FAILED_NOT_READY" }, { 7, "ERR_ABILITY_COOLDOWN" }, { 7, "ERR_SPELL_COOLDOWN" },
    { 8, "SPELL_FAILED_BAD_TARGETS" }, { 8, "ERR_INVALID_ATTACK_TARGET" },
    { 9, "ERR_NO_ATTACK_TARGET" }, { 9, "SPELL_FAILED_NO_VALID_TARGETS" },
    { 10, "SPELL_FAILED_TARGETS_DEAD" },
}

local errorCodes = nil

function QCB.ErrorCode(message)
    if not message then
        return 63
    end
    if not errorCodes then
        errorCodes = {}
        for _, entry in ipairs(ERROR_NAMES) do
            local text = _G[entry[2]]
            if type(text) == "string" and not errorCodes[text] then
                errorCodes[text] = entry[1]
            end
        end
    end
    return errorCodes[message] or 63
end
