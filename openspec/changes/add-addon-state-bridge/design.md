# Design

## Context

Client: WoW 3.3.5a (build 12340), Lua 5.1 UI API, running on the operator's own server. The bot captures the screen with mss (later bettercam). Nameplate CV stays the way to find things *in the world*; the bridge is for the player's *own* state, which the UI API exposes exactly.

## Decisions

1. **Pixel strip, not files or chat.** 3.3.5a addons cannot write files during play (SavedVariables are written only on logout/reload) and cannot open sockets. The screen is already being captured, so a pixel strip costs nothing extra. Alternative considered: OCR of an addon text frame. Rejected because it is slower and lossy.

2. **Encoding.** A row of N square blocks, each `block_px` (default 4 px at UI scale 1) wide, anchored `TOPLEFT` of `UIParent` at a fixed pixel offset and set to ignore UI scale (`SetScale(1/UIParent:GetEffectiveScale())`). Each block carries 3 bytes in R, G, B. To survive gamma and colour-space rounding, values are written as multiples of 4 (6 usable bits per channel) and decoded by rounding to the nearest multiple. Block 0 is a fixed magic colour; the last block is a checksum (sum mod 64 per channel). The decoder samples the centre pixel of each block.

3. **Decoder locates the strip once and then trusts the position.** At start-up and after a checksum failure the decoder searches the top-left 200×50 px for the magic block, then reads fixed offsets. A checksum failure on N consecutive frames marks the bridge offline (`player = None`) and the HUD shows `BRIDGE OFFLINE`.

4. **Values are normalised in Lua.** Health/power become 0–100, cooldowns become remaining tenths of a second capped at 6553.5 s (16 bits), and position becomes `GetPlayerMapPosition` × 65535 (16 bits each). 3.3.5a gives map position in zone-relative 0–1 coordinates, so the zone/map id goes along with it. Converting to yards is the navigation change's job.

5. **Frame counter detects freezes.** A 16-bit counter increments on every update. If it stops changing while capture keeps producing new frames, the game UI is frozen or hidden, and the state is treated as stale.

6. **Config lists the spells, the addon reads them.** `bridge.spells` (names) is written into the addon's `config.lua` by `tools/install_addon.py`, so cooldown slots match the rotation keybinds. The range-check spell is the first entry unless set explicitly.

## Risks / Trade-offs

- [UI hidden with Alt+Z or a full-screen frame covering the strip] → magic block missing, so the bridge goes offline and the bot pauses (safe direction).
- [Gamma, colour filters, HDR] → 6-bit quantisation plus checksum; the operator is told to use default gamma. The install tool includes a self-test pattern mode.
- [Addon errors] → the addon wraps its update in `pcall` and paints a distinct error magic, which the HUD reports.

## Open Questions

- Exact `Interface/AddOns` path on the operator's machine (asked by the install tool).
- UI scale and resolution used in game (the strip compensates, but the self-test should run once).
