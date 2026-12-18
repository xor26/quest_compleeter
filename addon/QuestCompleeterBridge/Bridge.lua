-- QuestCompleeterBridge: the strip frame, record building and update loop.
-- Format: addon/README.md (record version 3).

local QCB = QCB
local Read = QCB.Read

local INTERVAL = 1 / 30
local MAX_SPELLS = 8
local VITALS = 4
local BODY_BLOCKS = (QCB.HEADER_LEN + QCB.PAYLOAD_LEN) / 3 -- 20
QCB.RECORD_BLOCKS = 2 + BODY_BLOCKS + 1 -- magic, magic, body, checksum: 23
QCB.BLOCKS = QCB.RECORD_BLOCKS + VITALS -- then the vitals blocks: 27
local VERSION_PREFIX = "12."

-- Availability mask bits.
local AV_POWER, AV_CASTING, AV_TARGET, AV_GCD = 1, 2, 4, 8
local AV_SPELL_CD, AV_SPELL_USABLE, AV_RANGE, AV_POSITION = 16, 32, 64, 128
local AV_ZONE, AV_FACING, AV_BAGS, AV_FORM = 256, 512, 1024, 2048

local ERR_LUA, ERR_WRONG_CLIENT, ERR_NO_CONFIG = 1, 2, 3

local frame, textures = nil, {}
local elapsedSince = 0
local counter = 0
local uiErrorCode, uiErrorSeq = 0, 0
local selftest = false
local fault = nil -- error code that stops normal records
local reportedError = false

local function Config()
    return QCB_Config or {}
end

local function Print(text)
    if DEFAULT_CHAT_FRAME then
        DEFAULT_CHAT_FRAME:AddMessage("|cff33ff99QCB|r " .. text)
    end
end

-- -- painting ---------------------------------------------------------------------

-- Paint block i (1-based) with three sextets.
local function Paint(i, a, b, c)
    local t = textures[i]
    t:SetColorTexture(a / 63, b / 63, c / 63, 1)
    t:SetVertexColor(1, 1, 1)
end

local function PaintError(code)
    Paint(1, 63, 0, 63)
    Paint(2, 63, 63, 0)
    Paint(3, code, 0, 0)
    for i = 4, QCB.BLOCKS do
        Paint(i, 0, 0, 0)
    end
end

local function PaintRecord(buf)
    Paint(1, 63, 0, 63)
    Paint(2, 0, 63, 0)
    for block = 1, BODY_BLOCKS do
        local j = (block - 1) * 3
        Paint(block + 2, buf.s[j + 1], buf.s[j + 2], buf.s[j + 3])
    end
    Paint(QCB.RECORD_BLOCKS, QCB.Checksum(buf))
end

-- Form sextet: 0 = no form, 1..62 = the form id, 63 = any other id.
local function FormCode(id)
    if id >= 0 and id <= 62 then
        return id
    end
    return 63
end

-- -- record ---------------------------------------------------------------------

local function PutHeader(buf, recordType, mask)
    QCB.Put(buf, QCB.RECORD_VERSION, 1)
    QCB.Put(buf, recordType, 1)
    QCB.Put(buf, counter, 2)
    QCB.Put(buf, mask, 2)
end

-- Builds the state payload; returns the payload buffer and the mask.
local function BuildState()
    local p = QCB.NewBuffer()
    local mask = 0

    local powerType = Read.PowerType()
    if powerType ~= nil then
        mask = mask + AV_POWER
    end
    local level, combat, dead, ghost = Read.Player()
    local casting, channeling = Read.Casting()
    if casting ~= nil then
        mask = mask + AV_CASTING
    end
    QCB.Put(p, powerType or 0, 1)
    QCB.Put(p, level, 2)
    QCB.PutFlags(p, combat, dead, ghost, casting, channeling)

    local exists, tDead, tapped, isPlayer, reaction, tLevel, tClass = Read.Target()
    if exists ~= nil then
        mask = mask + AV_TARGET
    end
    local inRange = Read.InRange()
    if inRange ~= nil then
        mask = mask + AV_RANGE
    end
    QCB.PutFlags(p, exists, tDead, tapped, isPlayer, inRange)
    QCB.Put(p, reaction or 0, 1)
    QCB.Put(p, tLevel or 0, 2)
    QCB.Put(p, tClass or 0, 1)

    local form = Read.Form()
    if form ~= nil then
        mask = mask + AV_FORM
    end
    QCB.Put(p, form and FormCode(form) or 0, 1)

    local gcd = Read.Gcd()
    if gcd ~= nil then
        mask = mask + AV_GCD
    end
    QCB.Put(p, (gcd or 0) * 10, 2)

    local spells = Config().spells or {}
    local count, usableBits, anyCd, anyUsable = 0, 0, false, false
    local cds = {}
    for i = 1, MAX_SPELLS do
        local name = spells[i]
        local left, usable = nil, nil
        if name then
            count = i
            left, usable = Read.SpellCooldown(name)
        end
        if left ~= nil then
            anyCd = true
        end
        if usable ~= nil then
            anyUsable = true
            if usable then
                usableBits = usableBits + 2 ^ (i - 1)
            end
        end
        cds[i] = left or 0
    end
    if anyCd then
        mask = mask + AV_SPELL_CD
    end
    if anyUsable then
        mask = mask + AV_SPELL_USABLE
    end
    QCB.Put(p, count, 1)
    for i = 1, MAX_SPELLS do
        QCB.Put(p, cds[i] * 10, 3)
    end
    QCB.Put(p, usableBits, 2)

    local x, y = Read.Position()
    if x ~= nil then
        mask = mask + AV_POSITION
    end
    QCB.Put(p, (x or 0) * 262143, 3)
    QCB.Put(p, (y or 0) * 262143, 3)

    local zone = Read.Zone()
    if zone ~= nil then
        mask = mask + AV_ZONE
    end
    QCB.Put(p, zone or 0, 3)

    local facing = Read.Facing()
    if facing ~= nil then
        mask = mask + AV_FACING
        facing = facing / (2 * math.pi)
        facing = facing - math.floor(facing)
    end
    QCB.Put(p, (facing or 0) * 4095, 2)

    QCB.Put(p, uiErrorCode, 1)
    QCB.Put(p, uiErrorSeq, 1)

    local bags = Read.FreeBagSlots()
    if bags ~= nil then
        mask = mask + AV_BAGS
    end
    QCB.Put(p, bags or 0, 2)
    return p, mask
end

local function Render()
    counter = (counter + 1) % 4096
    if fault then
        PaintError(fault)
        return
    end
    local buf = QCB.NewBuffer()
    if selftest then
        PutHeader(buf, 2, 0) -- self-test
        for j = 0, QCB.PAYLOAD_LEN - 1 do
            QCB.Put(buf, (7 * j + 5) % 64, 1)
        end
    else
        local payload, mask = BuildState()
        PutHeader(buf, 1, mask)
        QCB.Concat(buf, payload)
    end
    PaintRecord(buf)
    QCB.PaintVitals(textures, QCB.RECORD_BLOCKS, selftest)
end

-- -- frame and scale ------------------------------------------------------------

-- One UI unit per screen pixel: a frame's pixel size is
-- units * effectiveScale * (screenHeight / 768).
local function ScreenHeight()
    if GetPhysicalScreenSize then
        local _, h = GetPhysicalScreenSize()
        if h and h > 0 then
            return h
        end
    end
    return Config().screen_height or 768
end

function QCB.ApplyScale()
    if not frame then
        return
    end
    frame:SetScale((768 / ScreenHeight()) / UIParent:GetEffectiveScale())
end

local function CreateStrip()
    local cfg = Config()
    local px = cfg.block_px or 4
    frame = CreateFrame("Frame", "QuestCompleeterBridgeFrame", UIParent)
    frame:SetFrameStrata("TOOLTIP")
    frame:SetWidth(px * QCB.BLOCKS)
    frame:SetHeight(px)
    frame:SetPoint("TOPLEFT", UIParent, "TOPLEFT", cfg.offset_x or 0, -(cfg.offset_y or 0))
    for i = 1, QCB.BLOCKS do
        local t = frame:CreateTexture(nil, "OVERLAY")
        t:SetWidth(px)
        t:SetHeight(px)
        t:SetPoint("TOPLEFT", frame, "TOPLEFT", (i - 1) * px, 0)
        textures[i] = t
    end
    QCB.ApplyScale()
end

-- -- lifecycle ----------------------------------------------------------------

local function CheckClient()
    if not QCB_Config then
        return ERR_NO_CONFIG
    end
    local version = GetBuildInfo and GetBuildInfo()
    if version and string.sub(version, 1, #VERSION_PREFIX) ~= VERSION_PREFIX then
        Print("needs a 12.x client, but this client is " .. version)
        return ERR_WRONG_CLIENT
    end
    return nil
end

local function OnUpdate(_, elapsed)
    elapsedSince = elapsedSince + (elapsed or 0)
    if elapsedSince < INTERVAL then
        return
    end
    elapsedSince = 0
    local ok, err = pcall(Render)
    if not ok then
        if not reportedError then
            reportedError = true
            Print("error: " .. tostring(err))
        end
        pcall(PaintError, ERR_LUA)
    end
end

-- UI_ERROR_MESSAGE carries (errorType, message).
local function OnEvent(_, e, a1, a2)
    if e == "UI_ERROR_MESSAGE" then
        uiErrorCode = QCB.ErrorCode(type(a1) == "number" and a2 or a1)
        uiErrorSeq = (uiErrorSeq + 1) % 64
    else -- UI_SCALE_CHANGED, DISPLAY_SIZE_CHANGED, PLAYER_ENTERING_WORLD
        QCB.ApplyScale()
    end
end

function QCB.Start()
    fault = CheckClient()
    CreateStrip()
    selftest = Config().selftest and true or false
    frame:SetScript("OnUpdate", OnUpdate)
    frame:SetScript("OnEvent", OnEvent)
    for _, e in ipairs({ "UI_ERROR_MESSAGE", "UI_SCALE_CHANGED", "DISPLAY_SIZE_CHANGED",
                         "PLAYER_ENTERING_WORLD" }) do
        pcall(frame.RegisterEvent, frame, e) -- a build without the event must not stop the strip
    end
end

function QCB.SetSelftest(on)
    selftest = on and true or false
end

function QCB.Status()
    local state = "running"
    if fault then
        state = "error " .. fault
    elseif selftest then
        state = "self-test"
    end
    return state, counter
end

SLASH_QCB1 = "/qcb"
SlashCmdList["QCB"] = function(msg)
    if msg == "selftest" then
        QCB.SetSelftest(not selftest)
    end
    local state, n = QCB.Status()
    Print(state .. ", record " .. n .. ", " .. QCB.BLOCKS .. " blocks" .. QCB.StatusNote())
end

QCB.Start()
