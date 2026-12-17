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
  brain/                  GameState, FSM, rotation policy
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
CPU and has to share it. Two measurements on the operator's PC (i5-13600KF,
14C/20T, 3440x1440, WoW running) show what the shipped settings buy.

Live loop, 60 s dry-run with OCR on and the preview open (stage table printed
on stop) - old defaults vs `configs/settings.yaml`:

| stage p50 ms | old defaults (`.pt`, 4 threads, capture 60) | shipped (`best.onnx`, 8 threads, capture 20) |
|---|---|---|
| capture_age | 16.0 | 15.4 |
| preprocess | 5.5 | 4.1 |
| infer | 76.2 | 47.3 |
| postprocess | 1.1 | 0.2 |
| classify | 0.2 | 0.3 |
| preview | 22.4 | 7.7 |
| **loop fps (median)** | **7.2** | **10.9** |

Offline, `tools/bench_detection.py --load 1` (load matching the game's
measured 1.4 cores; 40 frames, 3440x1440 -> `imgsz: 960`):

| backend | threads | total p50 | fps |
|---|---|---|---|
| PyTorch `.pt` | 4 | 77.3 ms | 13.0 |
| ONNX Runtime `.onnx` (shipped) | 8 | **45.2 ms** | **22.3** |

Capture on its own costs **24 % of one core at `target_fps: 20` vs 43 % at 60**
(`tools/measure_capture_cpu.py`), which is why the default dropped to 20.
PyTorch's CPU threads stall when they are preempted, which is what made the
`.pt` backend crawl live; the exported ONNX model at 8 threads is ~1.7x faster
under the same load. OpenVINO remains the alternative for other CPUs.

Recommended setup (already applied in `settings.yaml`, which ships
`best.onnx` + `threads: 8`):

```powershell
pip install -e ".[export,openvino]"
python tools/export_model.py                  # best.onnx + best_openvino_model/
python tools/validate_model.py --model best_openvino_model --device cpu   # mAP50 within 0.01 of best.pt
python tools/bench_detection.py --threads 2,4,6,8 --load 1   # pick the fastest row for your CPU
```

Then set `perception.yolo.model_path` and `perception.yolo.threads` to the
fastest row. Other knobs in `configs/settings.yaml`:

- `perception.ocr_mode: fast` - OCR reads ~10x cheaper (the stock text
  detector enlarges every plate crop ~2.3x). Switch after
  `tools/review_classification.py` shows the same names/levels as `full`.
- `perception.ocr_threads` (default 1), `capture.target_fps` (default 20),
  `capture.region: window` (capture only the game's client area),
  `capture.backend: bettercam` (DXGI, `pip install -e ".[capture-dx]"`; measured
  at twice mss's CPU and half its grab rate on the reference PC, so mss stays
  the default), `preview.fps` (default 15).
- `perception.ocr: false` - reaction-only targeting, no names/levels.

The preview HUD's second line shows the median time per stage
(`age | pre | infer | post | cls | dec | prev`); the full p50/p95 table is
logged when the bot stops.

## Tools

```powershell
python tools/collect_data.py --minutes 1 --interval 0.5   # capture frames + manifest (1280x544, into frames/source/)
python tools/resize_frames.py                             # re-size existing frames/ to 1280x544
python tools/validate_model.py                            # best.pt metrics + overlay review (val_review.html)
python tools/replay.py                                    # offline replay harness
python tools/export_model.py                              # best.pt -> ONNX / OpenVINO
python tools/bench_detection.py --threads 2,4 --load 8    # per-stage latency under CPU load
python tools/measure_capture_cpu.py --fps 20,60           # capture-thread CPU with the game up
python tools/install_addon.py --client wotlk --addons-dir <AddOns>  # bridge addon (vanilla|tbc|wotlk)
```

## Bridge addon

`addon/QuestCompleeterBridge` paints the player's state (HP, power, target,
cooldowns, range, map position, zone, facing, last UI error) into a 104 px
strip at the top-left of the screen; the bot decodes it every frame. It
supports the 1.12.1, 2.4.3 and 3.3.5a clients. Install it per client with
`tools/install_addon.py`, set `wow.client` and `bridge.enabled: true`, and
check `/qcb selftest` in game: the HUD shows `SELFTEST OK`. Full setup,
in-game check, API and troubleshooting: `docs/bridge.md`. Strip format:
`addon/README.md`.

## Spec-driven workflow

- `/openspec-propose "implement nameplate detection"` -> proposal, specs, design, tasks
- `/openspec-apply-change` -> implement the tasks
- `/openspec-archive-change` -> archive and update canonical specs

## Safety / scope

- Target game: **World of Warcraft: Forever** (official Blizzard release, level 60).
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
