-- QuestCompleeterBridge: sextet buffer and checksum (format: addon/README.md).

QCB = QCB or {}
local QCB = QCB

QCB.RECORD_VERSION = 4
QCB.HEADER_LEN = 6
QCB.PAYLOAD_LEN = 54

-- True if bit `b` (a power of two) is set in `v`.
function QCB.HasBit(v, b)
    return math.floor(v / b) % 2 == 1
end

function QCB.NewBuffer()
    return { n = 0, s = {} }
end

-- Append `value` as `width` big-endian sextets, saturating at 0 and the max.
function QCB.Put(buf, value, width)
    value = tonumber(value) or 0
    value = math.floor(value + 0.5)
    local limit = 64 ^ width
    if value < 0 then
        value = 0
    elseif value > limit - 1 then
        value = limit - 1
    end
    for i = width, 1, -1 do
        buf.s[buf.n + i] = value % 64
        value = math.floor(value / 64)
    end
    buf.n = buf.n + width
end

-- Append a flags sextet from up to six booleans (bit 0 first).
function QCB.PutFlags(buf, ...)
    local v, bitValue = 0, 1
    for i = 1, 6 do
        if (select(i, ...)) then
            v = v + bitValue
        end
        bitValue = bitValue * 2
    end
    QCB.Put(buf, v, 1)
end

-- Append every sextet of `other`.
function QCB.Concat(buf, other)
    for j = 1, other.n do
        buf.s[buf.n + j] = other.s[j]
    end
    buf.n = buf.n + other.n
end

-- Per-channel checksum: channel k (0, 1, 2) sums the sextets at 0-based
-- positions j with j mod 3 == k, mod 64.
function QCB.Checksum(buf)
    local c = { 0, 0, 0 }
    for j = 1, buf.n do
        local k = (j - 1) % 3 + 1
        c[k] = (c[k] + buf.s[j]) % 64
    end
    return c[1], c[2], c[3]
end
