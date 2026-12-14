# Design

## Context

Supported clients, all running against the operator's own servers:

| Client id | Name | Version (build) | Interface | Lua |
|---|---|---|---|---|
| `vanilla` | Classic | 1.12.1 (5875) | 11200 | 5.0 |
| `tbc` | The Burning Crusade | 2.4.3 (8606) | 20400 | 5.1 |
| `wotlk` | Wrath of the Lich King | 3.3.5a (12340) | 30300 | 5.1 |

The bot captures the screen with mss (later bettercam). Nameplate CV stays the way to find things *in the world*; the bridge is for the player's *own* state, which the UI API exposes exactly.

## Decisions

1. **Pixel strip, not files or chat.** None of these clients let an addon write files during play (SavedVariables are written only on logout/reload) or open sockets. The screen is already being captured, so a pixel strip costs nothing extra. Alternative considered: OCR of an addon text frame. Rejected because it is slower and lossy.

2. **Shared core, per-client compat layer.** The addon is split into:
   - `core/` (strip, encoder, checksum, throttle, error magic): client-independent.
   - `compat/<client>.lua`: one file per client, each defining the same reader table `QCB.Read` with the same function names and return shapes. The core only ever calls `QCB.Read.*`.

   Alternative considered: one file with `if version == ...` branches everywhere. Rejected because Lua 5.0 vs 5.1 syntax differences make a single file fragile, and per-client files are easier to test in game one at a time.

3. **The core is written in the Lua 5.0 / 5.1 common subset.** Rules for `core/` (checked by a lint script in tests):
   - no `#` length operator (use `table.getn`), no `%` operator (use `math.mod`/`math.fmod` through a local helper), no `...` in function bodies or `select` (use explicit parameters), no `string.gmatch` (5.0 calls it `string.gfind`), no bitwise ops (no reliable `bit` library on all three).
   - event and update handlers take their arguments explicitly and do not rely on the 1.12 implicit globals (`this`, `event`, `arg1`); the vanilla compat layer adapts those globals to explicit calls.
   - colour blocks use `texture:SetTexture(r, g, b, 1)`, which works on all three clients (`SetColorTexture` does not exist in them).

4. **Install tool assembles the addon per client.** These clients do not support multiple suffixed `.toc` files in one addon folder, so `tools/install_addon.py --client <id>` writes the `.toc` with that client's Interface number, copies `core/` plus only `compat/<id>.lua`, and writes `config.lua` from `bridge.spells`. At load the addon checks `GetBuildInfo()` against the expected build and paints the error magic on a mismatch (wrong client folder), so a misinstall is visible immediately.

5. **One record format with a client id and an availability mask.** The record carries `client` (1 = vanilla, 2 = tbc, 3 = wotlk) and a bitmask with one bit per optional field (encoded as plain integers, no Lua bit ops needed: the mask is summed from powers of two). The decoder sets a field to `None` when its bit is clear. Unavailable never means zero.

6. **Known API differences, resolved in the compat layer.** Each item is confirmed in game during task 3.1; the table is the starting assumption.

   | Field | 3.3.5a | 2.4.3 | 1.12.1 |
   |---|---|---|---|
   | power | `UnitPower`/`UnitPowerMax` or `UnitMana` | `UnitMana`/`UnitManaMax` | `UnitMana`/`UnitManaMax` |
   | casting | `UnitCastingInfo`/`UnitChannelInfo` | same | not available: track `SPELLCAST_START`/`_STOP`/`_FAILED`/`_INTERRUPTED` and `SPELLCAST_CHANNEL_*` events |
   | spell cooldown | `GetSpellCooldown(name)` | `GetSpellCooldown(name)` | `GetSpellCooldown(bookIndex, "spell")`: map names to spellbook slots by scanning `GetSpellName`, rescanned on `SPELLS_CHANGED` |
   | in range | `IsSpellInRange(name, "target")` | same | `IsActionInRange(slot)` on a configured action bar slot (`bridge.range_action_slot`) |
   | position | `GetPlayerMapPosition("player")` after `SetMapToCurrentZone()` | same | same |
   | zone key | quest database zone id, looked up from `GetRealZoneText()` in a name → id table the install tool writes for the client's locale (see `add-quest-automation`) | same | same |
   | facing | `GetPlayerFacing()` | not expected to exist: unavailable | unavailable |
   | free bag slots | `GetContainerNumFreeSlots(bag)` | same | count empty slots with `GetContainerItemInfo` |
   | last UI error | `UI_ERROR_MESSAGE` text compared with global strings (`ERR_BADATTACKFACING`, `SPELL_FAILED_OUT_OF_RANGE`, ...) mapped to codes; a constant missing on a client maps to "unknown" | same | `UI_ERROR_MESSAGE` with `arg1` |

   Where facing is unavailable, consumers (navigation, combat) estimate it from position changes while moving forward. That is their job, not the bridge's.

7. **Encoding.** A row of N square blocks, each `block_px` (default 4 px at UI scale 1) wide, anchored `TOPLEFT` of `UIParent` at a fixed pixel offset, in strata `TOOLTIP`, and scaled so one UI unit is one screen pixel (`SetScale((768 / screenHeight) / UIParent:GetEffectiveScale())`, screen height from the `gxResolution` CVar). Each block carries three 6-bit sextets in R, G, B, painted as `round(s × 255 / 63)` and decoded by rounding back; levels are ~4 apart, so decoding is exact up to ±1 per channel and the checksum catches larger errors. Blocks 0–1 are magic colours; the last block is a checksum (sum mod 64 per channel). The decoder samples the centre pixel of each block. The exact layout is in `addon/README.md`. The layout is the same on all clients; fields are laid out by the record version, never by client.

8. **Decoder locates the strip once and then trusts the position.** At start-up and after a checksum failure the decoder searches the top-left `bridge.search` area (default 400×120 px) for the magic blocks, estimates the block pitch from their widths and refines it until the checksum passes, then reads fixed offsets. A checksum failure on N consecutive frames marks the bridge offline (`player = None`) and the HUD shows `BRIDGE OFFLINE`.

9. **Values are normalised in Lua.** Health/power become 0–100, cooldowns become remaining tenths of a second (18 bits, up to ~7 h), position becomes `GetPlayerMapPosition` × 262143 (18 bits each) together with the zone key. Converting to yards is the navigation change's job, using a zone scale it measures itself.

10. **Frame counter detects freezes.** An 18-bit counter increments on every update. If it stops changing while capture keeps producing new frames, the game UI is frozen or hidden, and the state is treated as stale.

11. **Client mismatch check in the bot.** `wow.client` in config states which client the operator is running. If the decoded `client` differs, the bot logs an error and treats the bridge as offline, so it never applies one client's zone keys to another.

## Risks / Trade-offs

- [An API assumed above is missing or behaves differently on a client] → the compat reader returns "unavailable" for that field instead of erroring; task 3.1 confirms each field per client and updates the table.
- [Lua 5.0 code accidentally uses 5.1 syntax] → the core lint test, plus loading the core under both a Lua 5.0 and a 5.1 interpreter in tests when available.
- [Older clients on private servers with modified UI or other addons covering the corner] → magic block missing, so the bridge goes offline and the bot pauses (safe direction).
- [UI hidden with Alt+Z or a full-screen frame covering the strip] → same as above.
- [Gamma, colour filters, HDR] → 6-bit quantisation (exact to ±1 per channel) plus checksum; the operator is told to use default gamma. The install tool includes a self-test pattern mode.
- [Addon errors] → the addon wraps its update in `pcall` and paints a distinct error magic, which the HUD reports.
- [Three clients triple the live testing] → synthetic-strip tests cover the decoder for every client id; live checks run once per client.

## Open Questions

- `Interface/AddOns` path of each installed client on the operator's machine (asked by the install tool).
- UI scale and resolution used in each client (the strip compensates, but the self-test should run once per client).
- Whether the operator's 1.12.1 setup already has any extended-API addon or client patch; the design assumes the stock 1.12.1 API.
