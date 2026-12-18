# Proposal

## Why

The operator plays only on their own private server, which runs the modern 12.x client. The 1.12.1, 2.4.3 and 3.3.5a clients are no longer used. Supporting them costs a lot: a compat layer per client, a Lua 5.0/5.1 common-subset rule set, two record versions in the decoder (v1, and v2 with reserved fields that exist only to stay compatible with v1), a client id in every record and in the config, and tests that run every client. None of it helps the one client the bot plays.

## What Changes

- **BREAKING** Scope: one client, the modern 12.x client on the operator's own private server. The `vanilla`, `tbc` and `wotlk` clients are removed from code, config, tests and docs. Blizzard's official servers stay out of scope.
- **BREAKING** Strip format: record **version 3** replaces v1 and v2. No client id, no payload-length field, a 2-sextet frame counter, no reserved HP/power sextets, and the form field is covered by the availability mask. Header 6 + payload 54 = 60 sextets (20 blocks), then the checksum and the four vitals blocks, which are unchanged: 27 blocks, 108 px at 4 px. The decoder no longer reads v1 or v2; an old addon shows as `bad_header` until it is reinstalled.
- **BREAKING** Addon: the `core/` + `compat/` split is replaced by four flat files (`Encoder.lua`, `Readers.lua`, `Vitals.lua`, `Bridge.lua`). The Lua 5.0 restrictions are dropped (plain Lua 5.1). The lint now checks that no file reads health or power directly (`UnitHealth`, `UnitPower` and their max functions), since those are secret on 12.x.
- **BREAKING** Config: `wow.client` and `bridge.range_action_slot` are removed; `wow.interface` is required to install. The install tool loses `--client`.
- Decoder: `PlayerState.client`, the `wrong_client` status and `BridgeReader.client` are removed. `power_pct` is a float like the other vitals.
- Docs and specs: `AGENTS.md`, `README.md`, `docs/bridge.md`, `addon/README.md` and the `game-state` spec describe one client. Planned changes that named the old clients are updated.
- The `game-state` spec delta of `add-modern-client-vitals` (merged, live checks still open) is folded into this change, and its open live tasks move here, since they must now be run against record v3.

## Capabilities

### Modified Capabilities

- `game-state`: one supported client (modern 12.x), record version 3, curve-coloured vitals and shapeshift form.

## Impact

- **Removed**: `addon/QuestCompleeterBridge/compat/` (all four files), `addon/QuestCompleeterBridge/core/` (replaced by flat files), the v1/v2 decoding paths and their tests, the per-client fake APIs in `tests/test_bridge_addon.py`.
- **Code**: `perception/bridge.py`, `tools/install_addon.py`, `config.py`, `configs/settings.yaml`, `loop.py`, `telemetry/recorder.py`, `brain/combat.py` (comment only).
- **Operator**: reinstall the addon after this change (`python tools/install_addon.py`), then run `/qcb selftest`.
- **Unchanged**: the vitals blocks (encoding, markers, curves, self-test values), the field meanings, the liveness rules.
