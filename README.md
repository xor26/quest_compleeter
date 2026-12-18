# wowbot

Computer-vision driven World of Warcraft automation, built **spec-first** with
[OpenSpec](https://openspec.dev). This repository is currently a **scaffold**:
the interfaces and wiring exist, but perception and rotation logic are stubs.

## Layout

```
configs/settings.yaml     validated runtime configuration
src/wowbot/
  config.py               pydantic models + YAML loader
  loop.py                 real-time capture -> perceive -> decide -> act loop
  capture/                frame grabber (threaded latest-frame slot)
  perception/             detector protocol, nameplate CV, YOLO, tracker
  brain/                  GameState, FSM, rotation policy, combat loop
  nav/                    map scale, facing, go-to-point, routes, stuck recovery
  control/                input wrapper, humanized timing, safety
  telemetry/              latency metrics, session recorder
tools/                    data collection + offline replay harness
tests/                    unit tests + saved-frame fixtures
main.py                   thin launcher
openspec/                 specs, changes, archive (OpenSpec)
```

## Setup

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

Optional: `pip install -e ".[capture-dx]"` for DXGI capture, `".[yolo]"` for the
neural detector.

## Run

```powershell
python main.py            # dry-run + live preview window: frames with detections drawn on top
python main.py --no-preview  # same, but headless (no window)
python main.py --live     # sends input once armed: starts PAUSED, press F11 to arm, F12 to kill
python tools/smoke_yolo.py  # verify YOLO toolchain (needs pip install -e ".[yolo]")
```

The preview window shows what the model sees: the captured frame, detection
boxes (red=hostile, yellow=neutral, green=friendly, gray=unknown) with
the label `Name Lv<level> foe|friend|neutral`, and a HUD line with fps / detect
latency / FSM state / the key that would be pressed. `q`, `ESC`, or closing the
window stops the bot; Ctrl+C in the terminal works too. If the window says
"waiting for capture", the grabber isn't seeing the game (wrong
`capture.monitor`, or exclusive fullscreen — use windowed/borderless).

### Performance

The game keeps the GPU at ~99 % and most CPU cores busy, so detection runs on
CPU and has to share it. Measured offline with `tools/bench_detection.py`
(a YOLOv8n-size stand-in model, 3440x1440 frames, `imgsz: 960` -> 960x416 input,
16 busy-loop processes on a
20-core Linux machine standing in for the game; re-run it on your PC):

| backend | threads | p50 | fps |
|---|---|---|---|
| PyTorch `.pt` (ultralytics) | 2-all | 250-930 ms | 0.8-3 |
| ONNX Runtime `.onnx` | 4 | 46 ms | 20 |
| OpenVINO `*_openvino_model` | 4 | 28 ms | 34 |

PyTorch's CPU threads stall when they are preempted, which matches the
~2.5 fps seen live. Recommended setup:

```powershell
pip install -e ".[export,openvino]"
python tools/export_model.py                  # best.onnx + best_openvino_model/
python tools/validate_model.py --model best_openvino_model --device cpu   # mAP50 within 0.01 of best.pt
python tools/bench_detection.py --model best_openvino_model --threads 2,4,6 --load 8
```

Then set `perception.yolo.model_path: best_openvino_model` (or `best.onnx`)
and `perception.yolo.threads` to the fastest row. Other knobs in
`configs/settings.yaml`:

- `perception.ocr_mode: fast` - OCR reads ~10x cheaper (the stock text
  detector enlarges every plate crop ~2.3x). Switch after
  `tools/review_classification.py` shows the same names/levels as `full`.
- `perception.ocr_threads` (default 1), `capture.target_fps` (default 20),
  `capture.region: window` (capture only the game's client area),
  `capture.backend: bettercam` (DXGI, `pip install -e ".[capture-dx]"`),
  `preview.fps` (default 15).
- `perception.ocr: false` - reaction-only targeting, no names/levels.

The preview HUD's second line shows the median time per stage
(`age | pre | infer | post | cls | dec | prev`); the full p50/p95 table is
logged when the bot stops.

## Tools

```powershell
python tools/collect_data.py --minutes 1 --interval 0.5   # capture frames + manifest (1280x544, into frames/source/)
python tools/resize_frames.py                             # re-size existing frames/ to 1280x544
python tools/validate_model.py                            # best.pt metrics + overlay review (val_review.html)
python tools/replay.py --frames data/frames               # re-run the detector over saved frames
python tools/replay.py --session data/telemetry/<session> # re-run the brain over a recorded session, list changed actions
python tools/export_model.py                              # best.pt -> ONNX / OpenVINO
python tools/bench_detection.py --threads 2,4 --load 8    # per-stage latency under CPU load
python tools/install_addon.py --addons-dir <AddOns> --interface <n>  # bridge addon (12.x client)
python tools/record_route.py --name <route> [--loop]   # walk a path in game, save it as a route
python tools/map_scale.py list                         # measured map sizes (also: set, forget)
```

## Session recordings

With `telemetry.enabled` (the default) every run writes
`data/telemetry/<YYYYmmdd-HHMMSS>/`: downscaled JPEG frames (2 per second,
plus every frame that led to a key press), `decisions.jsonl` (one line per
loop tick: plates, the decoded bridge state, the brain's state, the key and
why), `session.json` and `summary.json`. Frames stop at
`telemetry.max_session_mb` (500 MB, roughly 15-25 minutes); decisions go on.
If the disk can't keep up, frames are dropped rather than slowing the bot.
To debug a bad run, send the session folder. `tools/replay.py --session`
re-runs the brain over it and lists where its key presses differ (add
`--perception` to re-run the detector on the saved frames). Old sessions are
not deleted automatically.

## Bridge addon

`addon/QuestCompleeterBridge` paints the player's state (HP, power, target,
cooldowns, range, map position and map id, facing, form, last UI error) into a
108 px strip at the top-left of the screen; the bot decodes it every frame. It
runs on the modern 12.x client, where HP and power are secret to addons: the
addon paints HP, mana, current power and target HP as colour-curve blocks.
Install it with `tools/install_addon.py` (set `wow.interface` and
`wow.addons_dir` first), set `bridge.enabled: true`, and
check `/qcb selftest` in game: the HUD shows `SELFTEST OK`. Full setup,
in-game check, API and troubleshooting: `docs/bridge.md`. Strip format:
`addon/README.md`.

## Combat loop (druid, bear only)

With `combat.enabled: true` (needs `bridge.enabled: true`) the brain runs a
bear-only loop: `Tab` to a valid target, bear form (`9`), Faerie Fire (`x`),
Maul (`1`) once per GCD until the target dies; then, out of combat, loot,
and below 70 % HP caster form (`9`), Rejuvenation (`q`) and Regrowth (`e`),
eat and drink if low, and repeat. All keys, thresholds and timeouts are under
`combat:` in `configs/settings.yaml`.

- **Emergency** (`combat.emergency.key`, off until set): pressed once in a
  fight below `below_hp`, then not again for `cooldown_s`. Use a bear-form
  spell or a potion.
- **Loot** (`combat.loot.key`, off until set): your "Interact with target"
  key, pressed once on the corpse after combat drops. Turn auto-loot on.
- **Eat and drink** (`combat.rest.eat_key` / `drink_key`, off until set):
  after the heal, in caster form, until health and mana are back to 95 %.
- **Facing and range**: each "target not in front" error in a fight turns a
  step (`a`/`d`, 250 ms, about 45 degrees) toward the nearest hostile plate,
  or left when none is on screen; each "out of range" error walks a step
  (`w`). Set a key to `null` to turn that part off; tune `turn_step_ms`.

If the strip reports no form (form unavailable), start in caster form: the
loop then assumes the form it last pressed for. The HUD shows the loop's state and the reason for each key. Spec:
`openspec/changes/add-combat-loop/`.

## Navigation

With `nav.enabled: true` (needs `bridge.enabled: true`) the bot walks to a
point (`nav.goto: [map id, x, y]`, x and y as `/qcb` shows them divided by
100) or along a recorded route (`nav.route: <name>`). Positions come only from
the bridge strip; nothing is read from the server or the game files.

- **Routes**: `python tools/record_route.py --name <name> [--loop]`, walk the
  path, stop with F12 or Ctrl+C. A waypoint every 10 yd goes to
  `data/routes/<name>.json`. A looped route is a grind path: with
  `combat.enabled: true` the combat loop Tabs for targets along it. A one-way
  route or a point is travel: the bot only fights back, and looks for targets
  again once it has arrived.
- **Map size**: the first time the bot navigates on a map it measures the map
  with two straight 3-second runs at 7 yd/s, then caches it in
  `data/map_scale.json`. Do this in caster or bear form, not slowed or
  mounted; `python tools/map_scale.py forget <map id>` makes it measure again.
- **Facing**: from the bridge when the client gives it; otherwise the bot walks
  forward for a second to learn which way it faces.
- **Stuck**: less than 1 yd in 2 s with forward held tries jump, strafe left
  and right (set `combat.movement.strafe_left` / `strafe_right` to your keys;
  off by default because Q and E are spells), then back off and turn. After 5
  tries it stops.
- **Combat**: navigation only moves you while the combat loop is looking for a
  target and you are out of combat. It releases forward before combat acts and
  resumes at the nearest of the next 5 waypoints afterwards.

Movement keys are `combat.movement` (`w`, `a`, `d`, `s`, `space`). The bridge
addon must be reinstalled for navigation (record version 4 sends the map id).
Spec: `openspec/changes/add-navigation/`.

## Spec-driven workflow

- `/openspec-propose "implement nameplate detection"` -> proposal, specs, design, tasks
- `/openspec-apply-change` -> implement the tasks
- `/openspec-archive-change` -> archive and update canonical specs

## Safety / scope

- Target: the operator's **own private server** only, with a modern 12.x client.
  Blizzard's official servers are out of scope.
- `safety.dry_run` defaults to **true**. `--live` sends real keypresses (SendInput),
  so only use it where automation is allowed.
- Live input starts **paused**; the operator arms it with `safety.pause_hotkey` (F11)
  and the same key pauses it again. `safety.kill_hotkey` (F12) releases every
  held key and exits. Both are global (pynput hook) and work while the game has focus.
- Live is refused (the session runs as dry-run) if the hotkey hook cannot start,
  or if the game runs as administrator and the bot does not.
- Limits: `safety.max_runtime_min` (always), `safety.max_actions_per_min` and
  `safety.stale_capture_s` (live). Keys are released on every exit path.
- No process-memory reads, no network interception.
