-- QuestCompleeterBridge: default state readers.
-- Each reader returns its values, or nil when this client (or the
-- configuration) cannot provide them. Compat files override what differs.
-- Lua 5.0/5.1 common subset only (see addon/README.md).

local QCB = QCB
QCB.Read = QCB.Read or {}
QCB.Compat = QCB.Compat or {}
local Read = QCB.Read
local Compat = QCB.Compat

local function Config()
    return QCB_Config or {}
end

-- -- event plumbing ---------------------------------------------------------
-- 5.1 clients pass (self, event, arg1); 1.12 passes nothing and sets the
-- globals `event` and `arg1`. Both are handled here.

function Compat.OnEvent(frame, fn)
    frame:SetScript("OnEvent", function(self, e, a1)
        if e == nil then
            e = event
            a1 = arg1
        end
        fn(e, a1)
    end)
end

function Compat.OnUpdate(frame, fn)
    frame:SetScript("OnUpdate", function(self, elapsed)
        if elapsed == nil then
            elapsed = arg1
        end
        fn(elapsed or 0)
    end)
end

-- RegisterEvent raises on events a client does not know; skip those.
function Compat.TryRegister(frame, name)
    pcall(frame.RegisterEvent, frame, name)
end

-- -- player -------------------------------------------------------------------

function Read.Player()
    local hp = QCB.Pct(UnitHealth("player"), UnitHealthMax("player"))
    local combat = UnitAffectingCombat("player") and true or false
    local ghost = UnitIsGhost("player") and true or false
    local dead = (UnitIsDeadOrGhost("player") and true or false) and not ghost
    return hp, UnitLevel("player") or 0, combat, dead, ghost
end

function Read.Power()
    local cur, max
    if UnitPower then
        cur, max = UnitPower("player"), UnitPowerMax("player")
    else
        cur, max = UnitMana("player"), UnitManaMax("player")
    end
    return QCB.Pct(cur, max), UnitPowerType("player") or 0
end

function Read.Casting()
    if not UnitCastingInfo then
        return nil
    end
    local casting = UnitCastingInfo("player") ~= nil
    local channeling = false
    if UnitChannelInfo then
        channeling = UnitChannelInfo("player") ~= nil
    end
    return casting, channeling
end

-- -- target -------------------------------------------------------------------

local CLASSIFICATION = { normal = 0, elite = 1, rareelite = 2, worldboss = 3, rare = 4, trivial = 5 }

function Read.Target()
    if not UnitExists("target") then
        return false
    end
    local dead = UnitIsDead("target") and true or false
    local tapped = (UnitIsTapped("target") and not UnitIsTappedByPlayer("target")) and true or false
    local isPlayer = UnitIsPlayer("target") and true or false
    local reaction = UnitReaction("player", "target") or 0
    local hp = QCB.Pct(UnitHealth("target"), UnitHealthMax("target"))
    local level = UnitLevel("target")
    local levelCode = 0
    if level == -1 then
        levelCode = 1
    elseif level and level > 0 then
        levelCode = level + 1
    end
    local class = CLASSIFICATION[UnitClassification("target") or "normal"] or 0
    return true, dead, tapped, isPlayer, reaction, hp, levelCode, class
end

-- -- spells -------------------------------------------------------------------

-- Remaining seconds of a (start, duration) cooldown pair.
function QCB.Remaining(start, duration)
    if not start or not duration or start <= 0 or duration <= 0 then
        return 0
    end
    local left = start + duration - GetTime()
    if left < 0 then
        left = 0
    end
    return left
end

-- 2.4.3 / 3.3.5a: cooldowns by spell name.
function Read.SpellCooldown(name)
    if not name then
        return nil
    end
    local start, duration = GetSpellCooldown(name)
    if start == nil then
        return nil -- not in the spellbook
    end
    local usable = nil
    if IsUsableSpell then
        usable = IsUsableSpell(name) and true or false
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
    if not name or not IsSpellInRange then
        return nil
    end
    if not UnitExists("target") then
        return false
    end
    return IsSpellInRange(name, "target") == 1
end

-- -- position -------------------------------------------------------------------

-- SetMapToCurrentZone moves the world map, so it is only called while the map
-- is closed; with the map open on another zone the position is unavailable.
function QCB.RefreshMap()
    if WorldMapFrame and WorldMapFrame:IsShown() then
        return
    end
    if SetMapToCurrentZone then
        SetMapToCurrentZone()
    end
end

function Read.Position()
    local x, y = GetPlayerMapPosition("player")
    if not x or not y or (x == 0 and y == 0) then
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
    if not name or name == "" then
        return 0
    end
    return zones[name] or 0
end

-- Shapeshift form id; only record v2 carries it.
function Read.Form()
    return nil
end

function Read.Facing()
    if not GetPlayerFacing then
        return nil
    end
    return GetPlayerFacing()
end

-- -- bags ---------------------------------------------------------------------

function Read.FreeBagSlots()
    local free = 0
    local bag = 0
    while bag <= 4 do
        if GetContainerNumFreeSlots then
            free = free + (GetContainerNumFreeSlots(bag) or 0)
        else
            local slots = GetContainerNumSlots(bag) or 0
            local slot = 1
            while slot <= slots do
                if not GetContainerItemInfo(bag, slot) then
                    free = free + 1
                end
                slot = slot + 1
            end
        end
        bag = bag + 1
    end
    return free
end

-- -- UI errors ------------------------------------------------------------------

-- Global string names per error code; names a client lacks are skipped.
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
        local i = 1
        while ERROR_NAMES[i] do
            local text = getglobal(ERROR_NAMES[i][2])
            if type(text) == "string" and not errorCodes[text] then
                errorCodes[text] = ERROR_NAMES[i][1]
            end
            i = i + 1
        end
    end
    return errorCodes[message] or 63
end
