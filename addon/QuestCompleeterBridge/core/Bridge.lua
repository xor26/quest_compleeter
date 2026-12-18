-- QuestCompleeterBridge: the strip frame, record building and update loop.
-- Lua 5.0/5.1 common subset only (see addon/README.md for the format).

local QCB = QCB
local Read = QCB.Read
local Compat = QCB.Compat
local imod = QCB.imod

local INTERVAL = 1 / 30
local MAX_SPELLS = 8
-- Record v1: 23 body blocks; v2 (modern): 24. A compat file may set
-- QCB.PAYLOAD_LEN / QCB.RECORD_VERSION / QCB.VITALS before this file loads.
local BODY_BLOCKS = (QCB.HEADER_LEN + QCB.PAYLOAD_LEN) / 3
QCB.RECORD_BLOCKS = 2 + BODY_BLOCKS + 1 -- magic, magic, body, checksum
QCB.BLOCKS = QCB.RECORD_BLOCKS + (QCB.VITALS or 0) -- then curve-painted vitals

-- Availability mask bits.
local AV_POWER, AV_CASTING, AV_TARGET, AV_GCD = 1, 2, 4, 8
local AV_SPELL_CD, AV_SPELL_USABLE, AV_RANGE, AV_POSITION = 16, 32, 64, 128
local AV_ZONE, AV_FACING, AV_UI_ERROR, AV_BAGS = 256, 512, 1024, 2048

local ERR_LUA, ERR_WRONG_CLIENT, ERR_NO_CONFIG = 1, 2, 3

local frame, textures = nil, {}
local elapsedSince, mapRefreshIn = 0, 0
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

-- Overridable: 12.x paints colours with SetColorTexture.
if not QCB.PaintBlock then
    function QCB.PaintBlock(texture, r, g, b)
        texture:SetTexture(r, g, b, 1)
    end
end

local function Paint(i, a, b, c)
    QCB.PaintBlock(textures[i], a / 63, b / 63, c / 63)
end

local function PaintError(code)
    Paint(1, 63, 0, 63)
    Paint(2, 63, 63, 0)
    Paint(3, code, QCB.CLIENT_ID or 0, 0)
    local i = 4
    while i <= QCB.BLOCKS do
        Paint(i, 0, 0, 0)
        i = i + 1
    end
end

local function PaintRecord(buf)
    local c1, c2, c3 = QCB.Checksum(buf)
    Paint(1, 63, 0, 63)
    Paint(2, 0, 63, 0)
    local block = 1
    while block <= BODY_BLOCKS do
        local j = (block - 1) * 3
        Paint(block + 2, buf.s[j + 1], buf.s[j + 2], buf.s[j + 3])
        block = block + 1
    end
    Paint(QCB.RECORD_BLOCKS, c1, c2, c3)
end

-- Shapeshift form sextet (record v2): nil -> 63 unavailable, 0 = no form,
-- 1..61 = the form id, 62 = any other id.
local function FormCode(id)
    if id == nil then
        return 63
    end
    if id >= 0 and id <= 61 then
        return id
    end
    return 62
end

-- -- record ---------------------------------------------------------------------

local function PutHeader(buf, recordType, mask)
    QCB.Put(buf, QCB.RECORD_VERSION, 1)
    QCB.Put(buf, QCB.CLIENT_ID, 1)
    QCB.Put(buf, recordType, 1)
    QCB.Put(buf, counter, 3)
    QCB.Put(buf, mask, 2)
    QCB.Put(buf, QCB.PAYLOAD_LEN, 2)
end

-- Builds the state payload; returns the payload buffer and the mask.
local function BuildState()
    local cfg = Config()
    local p = QCB.NewBuffer()
    local mask = 0

    local hp, level, combat, dead, ghost = Read.Player()
    local power, powerType = Read.Power()
    if power ~= nil then
        mask = mask + AV_POWER
    end
    local casting, channeling = Read.Casting()
    if casting ~= nil then
        mask = mask + AV_CASTING
    end
    QCB.Put(p, hp, 2)
    QCB.Put(p, power or 0, 2)
    QCB.Put(p, powerType or 0, 1)
    QCB.Put(p, level, 2)
    QCB.PutFlags(p, combat, dead, ghost, casting, channeling)

    local exists, tDead, tapped, isPlayer, reaction, tHp, tLevel, tClass = Read.Target()
    if exists ~= nil then
        mask = mask + AV_TARGET
    end
    local inRange = Read.InRange()
    if inRange ~= nil then
        mask = mask + AV_RANGE
    end
    QCB.PutFlags(p, exists, tDead, tapped, isPlayer, inRange)
    QCB.Put(p, reaction or 0, 1)
    QCB.Put(p, tHp or 0, 2)
    QCB.Put(p, tLevel or 0, 2)
    QCB.Put(p, tClass or 0, 1)

    local gcd = Read.Gcd()
    if gcd ~= nil then
        mask = mask + AV_GCD
    end
    QCB.Put(p, (gcd or 0) * 10, 2)

    local spells = cfg.spells or {}
    local count, usableBits, anyCd, anyUsable = 0, 0, false, false
    local cds = {}
    local bitValue = 1
    local i = 1
    while i <= MAX_SPELLS do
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
                usableBits = usableBits + bitValue
            end
        end
        cds[i] = left or 0
        bitValue = bitValue * 2
        i = i + 1
    end
    if anyCd then
        mask = mask + AV_SPELL_CD
    end
    if anyUsable then
        mask = mask + AV_SPELL_USABLE
    end
    QCB.Put(p, count, 1)
    i = 1
    while i <= MAX_SPELLS do
        QCB.Put(p, cds[i] * 10, 3)
        i = i + 1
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

    mask = mask + AV_UI_ERROR
    QCB.Put(p, uiErrorCode, 1)
    QCB.Put(p, uiErrorSeq, 1)

    local bags = Read.FreeBagSlots()
    if bags ~= nil then
        mask = mask + AV_BAGS
    end
    QCB.Put(p, bags or 0, 2)

    if QCB.RECORD_VERSION >= 2 then
        QCB.Put(p, FormCode(Read.Form()), 1)
        QCB.Put(p, 0, 2)
    end
    return p, mask
end

local function Concat(buf, payload)
    local j = 1
    while j <= payload.n do
        buf.s[buf.n + j] = payload.s[j]
        j = j + 1
    end
    buf.n = buf.n + payload.n
end

local function Render()
    counter = imod(counter + 1, 262144)
    if fault then
        PaintError(fault)
        return
    end
    local buf = QCB.NewBuffer()
    if selftest then
        PutHeader(buf, 62, 0)
        local j = 0
        while j < QCB.PAYLOAD_LEN do
            QCB.Put(buf, imod(7 * j + 5, 64), 1)
            j = j + 1
        end
    else
        local payload, mask = BuildState()
        PutHeader(buf, 1, mask)
        Concat(buf, payload)
    end
    PaintRecord(buf)
    if QCB.PaintVitals then
        QCB.PaintVitals(textures, QCB.RECORD_BLOCKS, selftest)
    end
end

-- -- frame and scale ------------------------------------------------------------

-- One UI unit per screen pixel: a frame's pixel size is
-- units * effectiveScale * (screenHeight / 768).
local function ScreenHeight()
    if QCB.ScreenHeight then
        local h = QCB.ScreenHeight()
        if h then
            return h
        end
    end
    local res = GetCVar and GetCVar("gxResolution")
    if res then
        local _, _, _, h = string.find(res, "(%d+)x(%d+)")
        if h then
            return tonumber(h)
        end
    end
    return Config().screen_height or 768
end

function QCB.ApplyScale()
    if not frame then
        return
    end
    local scale = (768 / ScreenHeight()) / UIParent:GetEffectiveScale()
    frame:SetScale(scale)
end

local function CreateStrip()
    local cfg = Config()
    local px = cfg.block_px or 4
    frame = CreateFrame("Frame", "QuestCompleeterBridgeFrame", UIParent)
    frame:SetFrameStrata("TOOLTIP")
    frame:SetWidth(px * QCB.BLOCKS)
    frame:SetHeight(px)
    frame:SetPoint("TOPLEFT", UIParent, "TOPLEFT", cfg.offset_x or 0, -(cfg.offset_y or 0))
    local i = 1
    while i <= QCB.BLOCKS do
        local t = frame:CreateTexture(nil, "OVERLAY")
        t:SetWidth(px)
        t:SetHeight(px)
        t:SetPoint("TOPLEFT", frame, "TOPLEFT", (i - 1) * px, 0)
        textures[i] = t
        i = i + 1
    end
    QCB.ApplyScale()
end

-- -- lifecycle ----------------------------------------------------------------

local function CheckClient()
    if not QCB_Config then
        return ERR_NO_CONFIG
    end
    if GetBuildInfo and QCB.VERSION_PREFIX then
        local version = GetBuildInfo()
        if version and string.sub(version, 1, string.len(QCB.VERSION_PREFIX)) ~= QCB.VERSION_PREFIX then
            Print("installed for " .. (QCB.CLIENT_NAME or "?") .. " but this client is " .. version)
            return ERR_WRONG_CLIENT
        end
    end
    return nil
end

local function OnUpdate(elapsed)
    elapsedSince = elapsedSince + elapsed
    mapRefreshIn = mapRefreshIn - elapsed
    if elapsedSince < INTERVAL then
        return
    end
    elapsedSince = 0
    if mapRefreshIn <= 0 then
        mapRefreshIn = 2
        pcall(QCB.RefreshMap)
    end
    local ok, err = pcall(Render)
    if not ok then
        if not reportedError then
            reportedError = true
            Print("error: " .. tostring(err))
        end
        pcall(PaintError, ERR_LUA)
    end
end

local function OnEvent(e, a1)
    if e == "UI_ERROR_MESSAGE" then
        uiErrorCode = QCB.ErrorCode(a1)
        uiErrorSeq = imod(uiErrorSeq + 1, 64)
    elseif e == "UI_SCALE_CHANGED" or e == "DISPLAY_SIZE_CHANGED" then
        QCB.ApplyScale()
    else -- zone changes, entering the world, the map closing
        mapRefreshIn = 0
        if e == "PLAYER_ENTERING_WORLD" then
            QCB.ApplyScale()
        end
    end
end

function QCB.Start()
    fault = CheckClient()
    CreateStrip()
    selftest = Config().selftest and true or false
    Compat.OnUpdate(frame, OnUpdate)
    Compat.OnEvent(frame, OnEvent)
    Compat.TryRegister(frame, "UI_ERROR_MESSAGE")
    Compat.TryRegister(frame, "UI_SCALE_CHANGED")
    Compat.TryRegister(frame, "DISPLAY_SIZE_CHANGED")
    Compat.TryRegister(frame, "PLAYER_ENTERING_WORLD")
    Compat.TryRegister(frame, "ZONE_CHANGED_NEW_AREA")
    Compat.TryRegister(frame, "ZONE_CHANGED")
    Compat.TryRegister(frame, "ZONE_CHANGED_INDOORS")
    if WorldMapFrame and WorldMapFrame.HookScript then
        WorldMapFrame:HookScript("OnHide", function() mapRefreshIn = 0 end)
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
    Print((QCB.CLIENT_NAME or "?") .. " " .. state .. ", record " .. n .. ", "
        .. QCB.BLOCKS .. " blocks" .. (QCB.StatusNote and QCB.StatusNote() or ""))
end

QCB.Start()
