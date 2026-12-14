-- QuestCompleeterBridge: sextet buffer and checksum.
-- Lua 5.0/5.1 common subset only (see addon/README.md).

QCB = QCB or {}
local QCB = QCB

QCB.RECORD_VERSION = 1
QCB.HEADER_LEN = 10
QCB.PAYLOAD_LEN = 59

-- a mod b for non-negative integers, without the 5.1-only % operator.
local function imod(a, b)
    return a - math.floor(a / b) * b
end
QCB.imod = imod

-- True if bit `b` (a power of two) is set in `v`. No bit library needed.
function QCB.HasBit(v, b)
    return imod(math.floor(v / b), 2) == 1
end

function QCB.NewBuffer()
    return { n = 0, s = {} }
end

-- Append `value` as `width` big-endian sextets, saturating at 0 and the max.
function QCB.Put(buf, value, width)
    value = tonumber(value) or 0
    value = math.floor(value + 0.5)
    local limit = 1
    local i = 1
    while i <= width do
        limit = limit * 64
        i = i + 1
    end
    if value < 0 then
        value = 0
    elseif value > limit - 1 then
        value = limit - 1
    end
    i = width
    while i >= 1 do
        buf.s[buf.n + i] = imod(value, 64)
        value = math.floor(value / 64)
        i = i - 1
    end
    buf.n = buf.n + width
end

-- Append a flags sextet from up to six booleans (bit 0 first).
function QCB.PutFlags(buf, f0, f1, f2, f3, f4, f5)
    local v = 0
    if f0 then v = v + 1 end
    if f1 then v = v + 2 end
    if f2 then v = v + 4 end
    if f3 then v = v + 8 end
    if f4 then v = v + 16 end
    if f5 then v = v + 32 end
    QCB.Put(buf, v, 1)
end

-- Per-channel checksum over the first `n` sextets: channel k (0, 1, 2) sums
-- the sextets at 0-based positions j with j mod 3 == k, mod 64.
function QCB.Checksum(buf)
    local c = { 0, 0, 0 }
    local j = 1
    while j <= buf.n do
        local k = imod(j - 1, 3) + 1
        c[k] = imod(c[k] + buf.s[j], 64)
        j = j + 1
    end
    return c[1], c[2], c[3]
end

-- Clamp a 0..1 ratio to a 0..100 percentage.
function QCB.Pct(cur, max)
    cur = tonumber(cur) or 0
    max = tonumber(max) or 0
    if max <= 0 then
        return 0
    end
    local p = cur / max * 100
    if p < 0 then p = 0 end
    if p > 100 then p = 100 end
    return p
end
