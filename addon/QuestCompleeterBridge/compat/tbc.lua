-- QuestCompleeterBridge: 2.4.3 (build 8606) overrides.
-- 2.4.3 has UnitCastingInfo, GetSpellCooldown/IsUsableSpell by name and
-- IsSpellInRange, so the default readers apply. It has no GetPlayerFacing:
-- facing stays unavailable and the bot estimates it from movement.

local QCB = QCB
QCB.CLIENT_ID = 2
QCB.CLIENT_NAME = "tbc"
QCB.VERSION_PREFIX = "2.4."

function QCB.Read.Facing()
    return nil
end
