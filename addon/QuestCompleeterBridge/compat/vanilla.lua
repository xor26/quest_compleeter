-- QuestCompleeterBridge: 1.12.1 (build 5875) overrides. Lua 5.0.
-- 1.12.1 lacks UnitCastingInfo, IsUsableSpell, IsSpellInRange and
-- GetPlayerFacing, and GetSpellCooldown takes a spellbook index, not a name.

local QCB = QCB
local Read = QCB.Read
local Compat = QCB.Compat
QCB.CLIENT_ID = 1
QCB.CLIENT_NAME = "vanilla"
QCB.VERSION_PREFIX = "1.12"

local function Config()
    return QCB_Config or {}
end

-- -- spellbook: name -> highest-rank index --------------------------------------

local book = nil

local function ScanSpellbook()
    book = {}
    local i = 1
    while true do
        local name = GetSpellName(i, BOOKTYPE_SPELL or "spell")
        if not name then
            break
        end
        book[name] = i -- ranks are listed low to high, so the last one wins
        i = i + 1
    end
end

function Read.SpellCooldown(name)
    if not name then
        return nil
    end
    if not book then
        ScanSpellbook()
    end
    local index = book[name]
    if not index then
        return nil
    end
    local start, duration = GetSpellCooldown(index, BOOKTYPE_SPELL or "spell")
    -- No IsUsableSpell in 1.12: usability is reported as unavailable.
    return QCB.Remaining(start, duration), nil
end

-- -- casting from events ------------------------------------------------------------

local casting, channeling = false, false

function Read.Casting()
    return casting, channeling
end

local events = CreateFrame("Frame")
Compat.OnEvent(events, function(e)
    if e == "SPELLCAST_START" then
        casting = true
    elseif e == "SPELLCAST_STOP" or e == "SPELLCAST_FAILED" or e == "SPELLCAST_INTERRUPTED" then
        casting = false
    elseif e == "SPELLCAST_CHANNEL_START" then
        channeling = true
    elseif e == "SPELLCAST_CHANNEL_STOP" then
        channeling = false
    elseif e == "SPELLS_CHANGED" or e == "LEARNED_SPELL_IN_TAB" or e == "PLAYER_ENTERING_WORLD" then
        book = nil
        if e == "PLAYER_ENTERING_WORLD" then
            casting, channeling = false, false
        end
    end
end)
Compat.TryRegister(events, "SPELLCAST_START")
Compat.TryRegister(events, "SPELLCAST_STOP")
Compat.TryRegister(events, "SPELLCAST_FAILED")
Compat.TryRegister(events, "SPELLCAST_INTERRUPTED")
Compat.TryRegister(events, "SPELLCAST_CHANNEL_START")
Compat.TryRegister(events, "SPELLCAST_CHANNEL_STOP")
Compat.TryRegister(events, "SPELLS_CHANGED")
Compat.TryRegister(events, "LEARNED_SPELL_IN_TAB")
Compat.TryRegister(events, "PLAYER_ENTERING_WORLD")

-- -- range: an action bar slot holding the range-check spell ---------------------

function Read.InRange()
    local slot = Config().range_action_slot
    if not slot or not IsActionInRange then
        return nil
    end
    if not UnitExists("target") then
        return false
    end
    return IsActionInRange(slot) == 1
end

function Read.Facing()
    return nil
end
