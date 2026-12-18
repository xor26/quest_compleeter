-- QuestCompleeterBridge: the four vitals blocks (format: addon/README.md, Vitals blocks).
--
-- Player HP, player mana, player current power and target HP are secret on
-- 12.x. The client turns each into a colour through a colour curve and the
-- addon paints that colour without ever reading it: the colour is never
-- tested or compared, only passed to SetVertexColor.

local QCB = QCB
local Plain = QCB.Plain

local MARKERS = { 48, 112, 176, 240 }
local SELFTEST = { 0, 0.2, 0.6, 1 } -- fraction of full scale per slot
local curves = nil
local vitalsError = nil

local function FullScale()
    return (QCB_Config or {}).curve_full_scale or 100
end

-- Slot i: x = 0 -> (0, 1, marker), x = full scale -> (1, 0, marker), linear.
local function Curves()
    if curves then
        return curves
    end
    curves = {}
    for i = 1, 4 do
        local m = MARKERS[i] / 255
        local c = C_CurveUtil.CreateColorCurve()
        if c.SetType and Enum and Enum.LuaCurveType then
            c:SetType(Enum.LuaCurveType.Linear)
        end
        c:AddPoint(0, CreateColor(0, 1, m, 1))
        c:AddPoint(FullScale(), CreateColor(1, 0, m, 1))
        curves[i] = c
    end
    return curves
end

local function PaintBlack(texture)
    texture:SetColorTexture(1, 1, 1, 1)
    texture:SetVertexColor(0, 0, 0)
end

-- Paint the colour `get()` returns; black (unavailable) if anything fails.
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

-- Paint slots 0..3 into textures[first + 1 .. first + 4].
function QCB.PaintVitals(textures, first, selftest)
    local c = Curves()
    if selftest then
        for i = 1, 4 do
            local curve, x = c[i], SELFTEST[i] * FullScale()
            PaintSlot(textures[first + i], function() return curve:Evaluate(x) end)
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
    if Plain(UnitExists("target")) then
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
        if ok and not QCB.Secret(v) and v ~= nil then
            note = ", hp raw " .. tostring(v)
        end
    end
    note = note .. ", full scale " .. FullScale()
    if vitalsError then
        note = note .. ", vitals error: " .. vitalsError
    end
    return note
end
