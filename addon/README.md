# QuestCompleeterBridge addon

Paints the player's state into a strip of solid-colour blocks at the top-left
of the screen; the bot captures the screen and decodes it
(`src/wowbot/perception/bridge.py`). It runs on one client only: the modern
12.x client on the operator's own private server.

Install:

```powershell
python tools/install_addon.py --addons-dir "<client folder>\Interface\AddOns"
```

In game: `/qcb` shows status, `/qcb selftest` toggles the test pattern.
Setup, configuration and troubleshooting: `docs/bridge.md`.

## Source layout

```
QuestCompleeterBridge/
  Encoder.lua   sextet buffer, checksum
  Readers.lua   state readers; every value is checked with issecretvalue
  Vitals.lua    colour curves and the four vitals blocks
  Bridge.lua    strip frame, record, update loop, /qcb
```

The install tool writes `QuestCompleeterBridge.toc` (Interface from
`wow.interface`) and `Config.lua`. Load order: `Config.lua`, `Encoder.lua`,
`Readers.lua`, `Vitals.lua`, `Bridge.lua`.

On 12.x, health and power are **secret values**: addon code may pass them to
widgets but may not do arithmetic, comparisons or boolean tests on them. The
addon therefore never calls `UnitHealth`, `UnitHealthMax`, `UnitPower` or
`UnitPowerMax` (the lint in `tests/test_bridge_addon.py` checks this); health
and power reach the strip only through colour curves (the vitals blocks).

## Record format (version 4, single source of truth)

Versions 1 and 2 were the multi-client formats; version 3 sent a zone id from a
name table where version 4 sends the map id. None of them is decoded any more.
An addon that still paints them is reported as `bad_header` (reinstall it).

### Sextets and blocks

Every record value is written as **sextets** (6-bit digits, 0..63). A block is
one square of `block_px` × `block_px` screen pixels whose R, G and B channels
carry three consecutive sextets. Sextet `s` is painted as channel value
`round(s × 255 / 63)` and decoded as `round(c × 63 / 255)`. Levels are about
4 apart, so a colour error of ±1 per channel still decodes exactly; anything
larger is caught by the checksum (keep the client's gamma at its default and
check with `/qcb selftest`). Multi-sextet fields are big-endian (first
sextet most significant) and saturate at their maximum.

### Strip

| Block | Content |
|---|---|
| 0 | magic `(63, 0, 63)` |
| 1 | `(0, 63, 0)` for a record, `(63, 63, 0)` for an error |
| 2 .. 21 | header (6 sextets) + payload (54 sextets) = 60 sextets = 20 blocks |
| 22 | checksum: channel *k* = sum of the sextets at positions *j* ≡ *k* (mod 3) of header + payload, mod 64 |
| 23 .. 26 | vitals slots 0..3 (8-bit colours, not sextets; not covered by the checksum) |

27 blocks in total, 108 px wide at the default 4 px. The decoder finds block 0,
estimates the block pitch from the widths of blocks 0 and 1, refines it
until the checksum passes, and samples the centre of each block, so it
tolerates a strip scaled to non-integer pixel sizes or a downscaled capture.

An **error strip** has block 1 = `(63, 63, 0)` and block 2 = `(code, 0, 0)`:
code 1 = Lua error in the update (the message is printed once in chat),
2 = the client is not a 12.x build, 3 = the addon was installed without a
`Config.lua`.

### Header (6 sextets)

| Sextets | Field |
|---|---|
| 1 | record version: 4 |
| 1 | record type: 1 = state, 2 = self-test |
| 2 | frame counter, +1 per painted record, wraps at 4096 |
| 2 | availability mask (bits below) |

### Availability mask

A clear bit means the field cannot be provided right now (the API is missing,
the value is secret, or the configuration lacks what it needs); the decoder
then reports it as unset, never as zero.

| Bit | Field(s) |
|---|---|
| 0 | power type |
| 1 | casting / channelling flags |
| 2 | target block (flags, reaction, level, classification) |
| 3 | GCD remaining |
| 4 | spell cooldowns |
| 5 | spell usability |
| 6 | target in range flag |
| 7 | map position |
| 8 | map id |
| 9 | facing |
| 10 | free bag slots |
| 11 | shapeshift form |

Player level, combat, dead, ghost and the last UI error are always present.
Level and the three flags have no bit: if one is secret it is written as
0 / false.

### Payload, record type 1 (54 sextets)

| Sextets | Field | Encoding |
|---|---|---|
| 1 | power type | `UnitPowerType`: 0 mana, 1 rage, 2 focus, 3 energy, 6 runic power, 8 lunar power; says what vitals slot 2 holds |
| 2 | player level | |
| 1 | player flags | bit 0 combat, 1 dead, 2 ghost, 3 casting, 4 channelling |
| 1 | target flags | bit 0 exists, 1 dead, 2 tapped by someone else, 3 is a player, 4 in range |
| 1 | target reaction | `UnitReaction("player", "target")` 1..8, 0 = none |
| 2 | target level | 0 = none, 1 = `??` (level -1), otherwise level + 1 |
| 1 | target classification | 0 normal, 1 elite, 2 rareelite, 3 worldboss, 4 rare, 5 trivial |
| 1 | shapeshift form | `GetShapeshiftFormID()`: 0 = no form, 1..62 = the form id, 63 = another id |
| 2 | GCD remaining | tenths of a second |
| 1 | configured spell count | 0..8 |
| 8 × 3 | spell cooldown remaining | tenths of a second, in `bridge.spells` order |
| 2 | spell usable | bit *i* = spell *i* is usable now |
| 3 | map x | `C_Map.GetPlayerMapPosition` x × 262143 |
| 3 | map y | same |
| 3 | map id | `C_Map.GetBestMapForUnit("player")`: the `uiMapID` that map x and y are relative to |
| 2 | facing | radians / 2π × 4095 |
| 1 | last UI error code | table below, 0 = none since login |
| 1 | UI error sequence | +1 per UI error, wraps at 64 |
| 2 | free bag slots | |

Known form ids (confirm in game): 1 cat, 3 travel, 4 aquatic, 5 bear (8 Dire
Bear, also read as bear), 27 and 29 flight, 31 moonkin, 36 treant.

Any secret target field (dead, tapped, player, reaction, level,
classification) makes the whole target block unavailable.

UI error codes: 1 target not in front, 2 out of range, 3 line of sight,
4 not enough power, 5 can't do that while moving, 6 inventory full,
7 not ready / on cooldown, 8 invalid target, 9 no target, 10 target dead,
63 any other error.

### Payload, record type 2 (self-test)

54 sextets, sextet *j* (0-based) = (7*j* + 5) mod 64; availability mask 0.
The decoder checks every sextet, and the four vitals blocks (below).

### Vitals blocks

Each block is painted by the client from a colour curve; the addon never sees
the value. Channels are 8-bit, **not** sextets:

- R = value × 255 (0 % → 0, 100 % → 255), linear
- G = 255 − R
- B = slot marker

| Slot | Block | Marker B | Value |
|---|---|---|---|
| 0 | 23 | 48 | player HP: `UnitHealthPercent("player", false, curve)` |
| 1 | 24 | 112 | player mana: `UnitPowerPercent("player", Enum.PowerType.Mana, false, curve)` |
| 2 | 25 | 176 | player current power (type from the record): `UnitPowerPercent("player", UnitPowerType("player"), false, curve)` |
| 3 | 26 | 240 | target HP: `UnitHealthPercent("target", false, curve)`, black when there is no target |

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
