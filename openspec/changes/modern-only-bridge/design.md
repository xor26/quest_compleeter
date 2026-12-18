# Design

## Context

The bridge was built for three old clients (1.12.1, 2.4.3, 3.3.5a, record v1) and then extended to a modern 12.x client (`add-modern-client-vitals`, record v2). Record v2 was v1 plus a form field and four curve-coloured vitals blocks; it kept v1's layout, so it carries a client id, a payload length, three reserved sextets where v1 had HP/power, and two more reserved sextets after the form. The operator now uses only the modern client.

## Decisions

1. **One client, no compat layer.** The modern readers become the only readers. The `Compat` event plumbing for 1.12 globals (`event`, `arg1`), the `gxResolution` scale path, `getglobal`, `SetTexture(r, g, b)` painting and every old-client fallback are removed. Files are flat: `Encoder.lua`, `Readers.lua`, `Vitals.lua`, `Bridge.lua`.

2. **Record version 3.** Layout (full table in `addon/README.md`):

   | Part | Sextets | Change from v2 |
   |---|---|---|
   | header | 6 | client id and payload length dropped; counter 3 → 2 sextets |
   | payload | 54 | HP %, power %, target HP % and 2 reserved sextets dropped; form moved next to the target block |
   | checksum | 1 block | same rule |
   | vitals | 4 blocks | unchanged |

   60 body sextets = 20 blocks, 27 blocks in total. The version number is 3, not 1, so an addon left over from before this change is refused (`bad_header`) instead of being misread.

   The counter wraps at 4096: at 30 records per second that is over two minutes, far more than the 1 s stale check needs.

3. **Form in the availability mask.** Bit 11 says whether the form is known. The form sextet is then 0 = no form, 1..62 = id, 63 = another id. The UI-error bit is dropped: on this client the error event is always available, so the field is always present (like level and the combat flags).

4. **Plain Lua 5.1.** The 5.0/5.1 common-subset lint is removed. In its place the lint forbids `UnitHealth`, `UnitHealthMax`, `UnitPower` and `UnitPowerMax` in addon code: those return secret values on 12.x, and the only correct path for health and power is the vitals curves. Existing `while` loops and the `imod` helper are not rewritten for style; `imod` is replaced by `%` where it was used.

5. **No client in config or state.** `wow.client`, `PlayerState.client`, `BridgeReader.client` and the `wrong_client` status are removed: with one client there is nothing to compare. The addon still checks `GetBuildInfo()` starts with `12.` and paints error 2 otherwise, which covers installing into the wrong game folder. `session.json` no longer records a client.

6. **`power_pct` is a float.** It comes from vitals slot 2, like HP and mana, so it is typed `float | None`.

7. **Fold the vitals spec delta.** `add-modern-client-vitals` is merged to main but its live checks are open, so it is not archived and its `game-state` delta is not applied. Both changes would modify the same requirements. This change carries the full new `game-state` requirements (supported client, addon, availability, decoding, vitals, form) and that change's delta is removed; its open live tasks move here and are run against record v3.

## Risks / Trade-offs

- [Format change before any live check of v2] → the vitals blocks, the only part that needed live proof, are unchanged; the record part uses the same sextet and checksum rules that already work. `/qcb selftest` after reinstalling checks both.
- [An old install keeps painting v2] → decoded as `bad_header`; the HUD shows it and `docs/bridge.md` says to reinstall.
- [Planned changes that assumed old-client data] → `add-quest-automation` planned to use the pfQuest database, which is built for the old clients. Its proposal is updated to say the quest data source for the modern client is an open question; no design is changed here.

## Implementation notes

- Self-test record type 2 (not 62), see task 1.1.
- Spec delta: three requirements are REMOVED and re-ADDED under new names, because OpenSpec does not let a MODIFIED block drop scenarios (task 1.2).
- `tests/test_bridge_addon.py` lint now has one job: no direct health/power reads, no `SetTexture`, no `getglobal`. The fake API is 12.x only.
