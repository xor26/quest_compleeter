# QuestCompleeterBridge addon

Paints the player's state into a strip of solid-colour blocks at the top-left
of the screen; the bot captures the screen and decodes it
(`src/wowbot/perception/bridge.py`). Supported clients: 1.12.1 (`vanilla`),
2.4.3 (`tbc`), 3.3.5a (`wotlk`), and a modern 12.x client (`modern`), on the
operator's own servers only.

Install for one client (run once per client):

```powershell
python tools/install_addon.py --client wotlk --addons-dir "C:\WoW335\Interface\AddOns"
```

In game: `/qcb` shows status, `/qcb selftest` toggles the test pattern.
Setup, configuration and troubleshooting: `docs/bridge.md`.

## Source layout

```
QuestCompleeterBridge/
  core/Encoder.lua   sextet buffer, checksum            (Lua 5.0/5.1 common subset)
  core/Readers.lua   default readers, feature-detected   (common subset)
  core/Bridge.lua    strip frame, record, update loop    (common subset)
  compat/vanilla.lua 1.12.1 overrides                    (Lua 5.0)
  compat/tbc.lua     2.4.3 overrides                     (Lua 5.1)
  compat/wotlk.lua   3.3.5a overrides                    (Lua 5.1)
  compat/modern.lua  12.x overrides: secret values, curves (Lua 5.1)
```

The install tool writes `QuestCompleeterBridge.toc` (Interface 11200 / 20400 /
30300, or `wow.interface` for `modern`) and `Config.lua`, and copies only that client's compat file. Load order:
`Config.lua`, `core/Encoder.lua`, `core/Readers.lua`, `compat/<client>.lua`,
`core/Bridge.lua`.

Lua rules for every file (checked by `tests/test_bridge_addon.py`): no `#`,
no `%` operator (use `QCB.imod`), no `...`/`select`, no `string.gmatch`, no
bitwise library, no `SetColorTexture`; handlers must work both with explicit
arguments (5.1 clients) and with the 1.12 globals `event`/`arg1`.

## Record format v1 and v2 (single source of truth)

Record **v1** is painted by the 1.12.1, 2.4.3 and 3.3.5a clients. Record
**v2** is painted by the `modern` client, where health and power are secret
values that addon code cannot do arithmetic on. v2 is v1 with a longer payload
(form + reserved) and four **vitals blocks** after the checksum block; see
[Record v2](#record-v2-modern-client) below. Everything not listed there is
the same in both versions.

### Sextets and blocks

Every value is written as **sextets** (6-bit digits, 0..63). A block is one
square of `block_px` × `block_px` screen pixels whose R, G and B channels carry
three consecutive sextets. Sextet `s` is painted as channel value
`round(s × 255 / 63)` and decoded as `round(c × 63 / 255)`. Levels are about
4 apart, so a colour error of ±1 per channel still decodes exactly; anything
larger is caught by the checksum (keep the client's gamma at its default and
check with `/qcb selftest`). Multi-sextet fields are big-endian
(first sextet most significant) and saturate at their maximum.

### Strip

| Block | Content |
|---|---|
| 0 | magic `(63, 0, 63)` |
| 1 | `(0, 63, 0)` for a record, `(63, 63, 0)` for an error |
| 2 .. 24 | header (10 sextets) + payload (59 sextets) = 69 sextets = 23 blocks |
| 25 | checksum: channel *k* = sum of the sextets at positions *j* ≡ *k* (mod 3) of header + payload, mod 64 |

26 blocks in total, 104 px wide at the default 4 px. The decoder finds block 0,
estimates the block pitch from the widths of blocks 0 and 1, refines it
until the checksum passes, and samples the centre of each block, so it
tolerates a strip scaled to non-integer pixel sizes or a downscaled capture.

An **error strip** has block 1 = `(63, 63, 0)` and block 2 = `(code, client, 0)`:
code 1 = Lua error in the update (the message is printed once in chat),
2 = the client build does not match the client the addon was installed for,
3 = the addon was installed without a `Config.lua`.

### Header (10 sextets)

| Sextets | Field |
|---|---|
| 1 | record version: 1, or 2 on the modern client |
| 1 | client: 1 = vanilla, 2 = tbc, 3 = wotlk, 4 = modern |
| 1 | record type: 1 = state, 62 = self-test (2 reserved for the quest log) |
| 3 | frame counter, +1 per painted record, wraps at 262144 |
| 2 | availability mask (bits below) |
| 2 | payload length in sextets: 59 (v1), 62 (v2) |

### Availability mask

A clear bit means the client (or the configuration) cannot provide the field;
the decoder then reports it as unset, never as zero.

| Bit | Field(s) |
|---|---|
| 0 | player power %, power type |
| 1 | casting / channelling flags |
| 2 | target block (flags, reaction, HP %, level, classification) |
| 3 | GCD remaining |
| 4 | spell cooldowns |
| 5 | spell usability |
| 6 | target in range flag |
| 7 | map position |
| 8 | zone id |
| 9 | facing |
| 10 | last UI error |
| 11 | free bag slots |

Player HP %, player level, combat, dead and ghost are always present.

### Payload, record type 1 (59 sextets)

| Sextets | Field | Encoding |
|---|---|---|
| 2 | player HP % | 0..100 |
| 2 | player power % | 0..100 |
| 1 | power type | `UnitPowerType`: 0 mana, 1 rage, 2 focus, 3 energy, 6 runic power, 8 lunar power |
| 2 | player level | |
| 1 | player flags | bit 0 combat, 1 dead, 2 ghost, 3 casting, 4 channelling |
| 1 | target flags | bit 0 exists, 1 dead, 2 tapped by someone else, 3 is a player, 4 in range |
| 1 | target reaction | `UnitReaction("player", "target")` 1..8, 0 = none |
| 2 | target HP % | 0..100 |
| 2 | target level | 0 = none, 1 = `??` (level -1), otherwise level + 1 |
| 1 | target classification | 0 normal, 1 elite, 2 rareelite, 3 worldboss, 4 rare, 5 trivial |
| 2 | GCD remaining | tenths of a second |
| 1 | configured spell count | 0..8 |
| 8 × 3 | spell cooldown remaining | tenths of a second, in `bridge.spells` order |
| 2 | spell usable | bit *i* = spell *i* is usable now |
| 3 | map x | `GetPlayerMapPosition` × 262143 |
| 3 | map y | same |
| 3 | zone id | quest database zone id from the zone name table in `Config.lua`, 0 = unknown |
| 2 | facing | radians / 2π × 4095 |
| 1 | last UI error code | table below, 0 = none since login |
| 1 | UI error sequence | +1 per UI error, wraps at 64 |
| 2 | free bag slots | |

UI error codes: 1 target not in front, 2 out of range, 3 line of sight,
4 not enough power, 5 can't do that while moving, 6 inventory full,
7 not ready / on cooldown, 8 invalid target, 9 no target, 10 target dead,
63 any other error.

### Payload, record type 62 (self-test)

59 sextets, sextet *j* (0-based) = (7*j* + 5) mod 64; availability mask 0.
The decoder checks every sextet; `/qcb selftest` toggles it.

## Record v2 (modern client)

### Layout

| Block | Content |
|---|---|
| 0, 1 | magic, as in v1 |
| 2 .. 25 | header (10 sextets) + payload (62 sextets) = 72 sextets = 24 blocks |
| 26 | checksum over header + payload, as in v1 |
| 27 .. 30 | vitals slots 0..3 (not covered by the checksum) |

31 blocks in total, 124 px at the default 4 px.

### Payload v2 (62 sextets)

The 59 sextets of the v1 state payload, then:

| Sextets | Field | Encoding |
|---|---|---|
| 1 | shapeshift form | `GetShapeshiftFormID()`: 0 = no form, 1..61 = the form id, 62 = another id, 63 = unavailable |
| 2 | reserved | 0 |

In v2 the v1 fields **player HP %**, **player power %** and **target HP %**
are reserved and written as 0: those values come from the vitals blocks. The
power type sextet stays and says what vitals slot 2 holds. Known form ids
(confirm in game): 1 cat, 3 travel, 4 aquatic, 5 bear (8 Dire Bear, also read as bear), 27 and 29 flight,
31 moonkin, 36 treant.

Any other v1 field that is a secret value on this client is reported
unavailable through the availability mask (the whole target block when any
target field is secret).

The self-test record (type 62) carries 62 pattern sextets: sextet *j* =
(7*j* + 5) mod 64.

### Vitals blocks

Each block is painted by the client from a colour curve; the addon never sees
the value. Channels are 8-bit, **not** sextets:

- R = value × 255 (0 % → 0, 100 % → 255), linear
- G = 255 − R
- B = slot marker

| Slot | Block | Marker B | Value |
|---|---|---|---|
| 0 | 27 | 48 | player HP: `UnitHealthPercent("player", false, curve)` |
| 1 | 28 | 112 | player mana: `UnitPowerPercent("player", 0, false, curve)` |
| 2 | 29 | 176 | player current power (power type from the record): `UnitPowerPercent("player", UnitPowerType("player"), false, curve)` |
| 3 | 30 | 240 | target HP: `UnitHealthPercent("target", false, curve)`, black when there is no target |

A block is valid when |R + G − 255| ≤ 4 and |B − marker| ≤ 4; the value is
((R + 255 − G) / 2) / 255 × 100 %. Anything else, including black
`(0, 0, 0)` (unavailable), decodes as unset. Resolution is about 0.4 %.

Each curve has two linear points, `x = 0 → (0, 1, m)` and
`x = full scale → (1, 0, m)`, with `m` = marker / 255. The full scale is
`bridge.curve_full_scale` (100 or 1, whichever range the client's percent
functions return; `/qcb` prints the player's raw value when it is not
secret).

In self-test the four vitals blocks are evaluated with `curve:Evaluate` at
known inputs: slot 0 = 0 %, slot 1 = 20 %, slot 2 = 60 %, slot 3 = 100 %
(R = 0, 51, 153, 255). The decoder checks each within 1 %.
