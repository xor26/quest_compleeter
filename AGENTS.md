# Agent guide: wowbot (quest_compleeter)

A computer-vision World of Warcraft bot: screen capture → perception
(YOLO nameplates + OCR, and the bridge addon strip) → brain (FSM, rotation) →
input. It is built spec-first with OpenSpec. `README.md` covers layout, setup and
running. This file lists what an agent needs to know before changing anything.

## Scope (do not widen)

- Client: **one modern 12.x client**, which the operator runs on their own
  private server. The 1.12.1, 2.4.3 and 3.3.5a clients were dropped
  (`modern-only-bridge`); don't add them back. Blizzard's official servers
  (retail, Classic, WoW Forever) are out of scope.
- No process-memory reads, no packet interception, and **no data from the
  server**. Game state comes from pixels only: the screen, plus the strip our
  own addon paints. Offline data (e.g. the pfQuest quest DB) is fine. Wowhead
  scraping was rejected.
- On 12.x many values are *secret* to addons (health and power always). A
  field the addon can't provide is `None` (unavailable), never a fake zero.

## Where things are

| Topic | Read |
|---|---|
| Bridge addon: setup, install, in-game check, API, troubleshooting | **`docs/bridge.md`** |
| Bridge strip format (single source of truth) | `addon/README.md` |
| Current requirements | `openspec/specs/<capability>/spec.md` |
| Planned work and open tasks | `openspec/changes/<change>/tasks.md` (`openspec list`) |
| Finished changes and their design notes | `openspec/changes/archive/` |
| Runtime config (validated by pydantic in `src/wowbot/config.py`) | `configs/settings.yaml` |
| Safety (dry-run default, F11 arm/pause, F12 kill, limits) | `README.md` → Safety, `openspec/specs/safety/` |

## Commands

```bash
pip install -e ".[dev]"                # dev extra includes pytest, ruff, lupa (runs the addon Lua in tests)
pytest -q                              # full suite; a "terminate called without an active exception"
                                       # line at exit comes from the OCR runtime, not a failure
ruff check .
openspec list
openspec validate <change> --strict
python main.py                         # dry-run with preview; never pass --live unless the operator asks
python tools/install_addon.py --addons-dir <AddOns> --interface <n>  # see docs/bridge.md
```

The bot itself runs on the operator's Windows PC. Agents usually work on Linux
without the game, so anything marked "live" in a tasks file needs the
operator. Do not tick live tasks yourself; write down what remains instead.

## Workflow rules

- Spec-first: new behaviour goes through an OpenSpec change (proposal, design,
  spec deltas, tasks). Tick tasks only when done, and add short notes on what
  changed from the plan.
- Keep specs, `addon/README.md`, `docs/bridge.md` and the code in step. When
  you change the strip format, change the README first, then the Lua encoder
  and the Python decoder together.
- Addon Lua is plain Lua 5.1 and must never read health or power directly
  (rules in `docs/bridge.md` §7). The lint in `tests/test_bridge_addon.py`
  enforces it.
- Before finishing: `pytest -q`, `ruff check .`, and `openspec validate --strict`
  for the change you touched.
- Git: work on a branch named after the change, and commit, merge or push only
  when the operator asks.
