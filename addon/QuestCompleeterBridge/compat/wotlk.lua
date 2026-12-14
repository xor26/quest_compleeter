-- QuestCompleeterBridge: 3.3.5a (build 12340) overrides.
-- The default readers already use the 3.3.5a API (UnitPower, UnitCastingInfo,
-- GetSpellCooldown by name, IsSpellInRange, GetPlayerFacing); only the client
-- identity is set here.

local QCB = QCB
QCB.CLIENT_ID = 3
QCB.CLIENT_NAME = "wotlk"
QCB.VERSION_PREFIX = "3.3."
