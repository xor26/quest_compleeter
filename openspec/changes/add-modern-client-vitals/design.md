# Design

## Context

| Client id | Number | Version | Interface | Lua | Where |
|---|---|---|---|---|---|
| `vanilla` | 1 | 1.12.1 (5875) | 11200 | 5.0 | operator's server |
| `tbc` | 2 | 2.4.3 (8606) | 20400 | 5.1 | operator's server |
| `wotlk` | 3 | 3.3.5a (12340) | 30300 | 5.1 | operator's server |
| `modern` | 4 | 12.x (build to confirm) | from `wow.interface` | 5.1 | operator's own private server only |

On 12.x, combat API functions return **secret values** (patch 12.0.0). Tainted addon code may store and pass them, and native widget APIs accept them (`StatusBar:SetValue`, and color curves through `UnitHealthPercent` / `UnitPowerPercent`), but arithmetic, comparisons, boolean tests, `#` and table indexing on a secret value raise a Lua error. `issecretvalue(v)` tells them apart. Documented as **not** secret: `UnitPowerType`, `GetShapeshiftForm` (and, assumed, `GetShapeshiftFormID`, `UnitExists`).

Relevant signatures (warcraft.wiki.gg, checked 2026-12):

```
result = UnitHealthPercent(unit [, usePredicted [, curve]])
result = UnitPowerPercent(unitToken [, powerType [, unmodified [, curve]]])
-- result: number without a curve; the curve evaluated at the percentage with one
--         (a colour for a ColorCurve). Secret when the input is secret.
```

The bot runs at ~10 fps, so the vitals must cost no more than the existing strip (~0.1 ms per frame).

## Decisions

1. **Curve colours, not CV on unit frames.** Each value is turned into a colour by the client and painted into one block of the strip. The addon never reads the number. Alternatives considered:
   - *Count filled pixels on the default player/target frame bars.* Also microseconds, but depends on UI layout, scale, textures, heal-prediction and absorb overlays, and needs calibration. Kept only as the mana fallback (decision 8).
   - *OCR or a model on the status text.* Tens of milliseconds per read for no gain. Rejected.
   - *`StatusBar` fill length.* Works with secret values too, but reading it means scanning a whole bar instead of one pixel. Rejected.

2. **Vitals block encoding.** One block per value, same size and pitch as the record blocks:
   - R = value × 255 (0 % → 0, 100 % → 255)
   - G = 255 − R (redundant complement)
   - B = slot marker: 48, 112, 176, 240 for slots 0-3
   
   The colour curve has two points, `x = 0 → (0, 1, m)` and `x = X → (1, 0, m)` (linear), where `X` is the function's full-scale value (1 or 100; open question 1). The decoder accepts a block only if `|R + G − 255| ≤ 4` and `|B − marker| ≤ 4`, and reports `R / 255 × 100`. Resolution is about 0.4 %, error ±1 level. This replaces the checksum, which the addon cannot compute over secret values.
   
   **Unavailable** is painted black `(0, 0, 0)` (fails the complement test, so it decodes to `None`), for example when there is no target.

3. **Slots.**

   | Slot | Value | Call |
   |---|---|---|
   | 0 | player HP % | `UnitHealthPercent("player", false, curve0)` |
   | 1 | player mana % | `UnitPowerPercent("player", Enum.PowerType.Mana, false, curve1)` |
   | 2 | player current power % | `UnitPowerPercent("player", UnitPowerType("player"), false, curve2)` |
   | 3 | target HP % | `UnitHealthPercent("target", false, curve3)` if `UnitExists("target")`, else black |

   `usePredicted = false`: the bot wants the real value, not one that already counts incoming heals.
   
   Slot 2 is always painted. The decoder reports it as `power_pct` and pairs it with `power_type` from the record: energy in cat form, rage in bear form. When the current power type is mana, `power_pct` repeats `mana_pct`; consumers use `mana_pct` for mana.

4. **Record v2 = v1 + form + vitals.** Header unchanged except version 2 and payload length 62. Payload v2 = the 59 v1 sextets, then:
   - 1 sextet shapeshift form: `GetShapeshiftFormID()` when it is 1..61, 0 = none (caster), 62 = other, 63 = unavailable.
   - 2 sextets reserved, 0.
   
   In v2 the payload's player HP %, player power % and target HP % sextets are reserved and written as 0; the decoder takes those values from the vitals blocks. Body = 10 + 62 = 72 sextets = 24 blocks, so the record is 2 + 24 + 1 = 27 blocks, followed by the 4 vitals blocks: 31 blocks, 124 px at 4 px. The layout is chosen by record version, not by client, as in v1. v1 stays for the three older clients.
   
   Decoder form names: 1 cat, 5 bear, 3 travel, 4 aquatic, 27/29 flight, 31 moonkin, 36 treant; any other value is reported as `other`. Confirm the ids in game.

5. **The modern compat layer never touches a secret.** `compat/modern.lua` overrides every reader. Each non-vitals field goes through `QCB.Plain(v)`: `nil` (unavailable) if `issecretvalue(v)`, otherwise `v`. A reader that would need arithmetic on a possibly secret value (cooldowns, cast info, target level) reports the field unavailable when it is secret. The core's update stays wrapped in `pcall`, so any missed case paints the error strip rather than wrong values.

6. **Painting and scale hooks.** `SetTexture(r, g, b, a)` no longer paints colours on 12.x, and the `gxResolution` CVar is gone. The core gets two hooks, `QCB.PaintBlock(texture, r, g, b)` and `QCB.ScreenHeight()`, with the current behaviour as default. `compat/modern.lua` overrides them with `SetColorTexture` and `GetPhysicalScreenSize()`. Vitals blocks use a white `SetColorTexture(1, 1, 1, 1)` texture tinted with `SetVertexColor(color:GetRGB())`. The lint keeps rejecting `SetColorTexture` everywhere except `compat/modern.lua`.

7. **Self-test.** `/qcb selftest` on `modern` paints the v1-style self-test record and evaluates the same four curves at known, non-secret inputs (0, 25 %, 50 %, 100 %) through `curve:Evaluate`. The decoder checks those exact values. This catches the full-scale question (open question 1), colour management and vertex-colour rounding before any live use.

8. **Mana fallback for forms.** If slot 1 does not track mana while in cat or bear form (open question 2), the addon paints it black in those forms, and the bot reads the druid's alternate mana bar under the player frame instead: one row through the bar, count pixels close to the mana bar's blue, divided by the bar width calibrated once out of form (where slot 1 is valid). This is implemented only if the live test needs it.

## Risks / Trade-offs

- [Full-scale of the percent functions (0-1 or 0-100)] → the self-test shows it immediately (decision 7); the curve's `X` is one constant.
- [Mana not returned in forms] → decision 8.
- [The 12.x API changes between builds; one addon author reports `UnitHealthPercent` becoming secret in some encounters] → that does not matter here, because curves accept secret input. If a curve call itself errors, `pcall` paints the error strip and the bot goes offline (safe direction).
- [Colour management, HDR, gamma, or vertex-colour rounding shift colours by more than ±4] → the complement and marker tests reject the block (unavailable, not wrong); default gamma, no HDR, checked with the self-test.
- [The vitals blocks and the record could come from different painted frames] → both are painted in the same `OnUpdate`, and the capture is a single grab; the frame counter still detects a frozen UI.
- [Wider scope (a modern client)] → limited to the operator's own private server; Blizzard's official servers stay out of scope, stated in `AGENTS.md`, `README.md` and the spec.

## Open Questions

1. Full-scale value of `UnitHealthPercent` / `UnitPowerPercent` with a curve (1 or 100).
2. Whether `UnitPowerPercent("player", Enum.PowerType.Mana, ...)` returns mana while in cat or bear form.
3. The exact client build and Interface number on the operator's server.
4. Whether `GetShapeshiftFormID` exists and is non-secret on that build (otherwise fall back to `GetShapeshiftForm` with a per-character index map in config).
5. Whether other fields used by the bot (target reaction, level, cast info, cooldowns, map position) are secret on that build in combat.

## Implementation notes (2026-12-18)

- Player level and the combat/dead/ghost flags have no availability bit in the record, so on `modern` a secret one is written as 0 / false. Any secret target field (dead, tapped, player, reaction, level, classification) makes the whole target block unavailable; the target HP vitals block is then not attached to a target.
- Self-test inputs are 0, 20, 60 and 100 % (not 25 / 50 %), so every expected R value is a whole byte.
- Tests model secret values as Lua tables whose arithmetic and ordering raise. Boolean tests on a secret cannot be trapped in plain Lua; the compat code checks `issecretvalue` before every test, and the live check (task 4.2) is the real proof.
