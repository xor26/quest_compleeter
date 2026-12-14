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
python main.py --live     # opts out of dry-run (input execution is out of scope for v0)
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

The game itself keeps the GPU busy, so GPU inference queues behind its frames
(~480 ms/frame at `imgsz: 1280`, i.e. ~2 fps). The shipped defaults run YOLO on
CPU at `imgsz: 960` (~100 ms/frame, ~10 fps, mAP50 0.98 vs 0.99 at 1280). Names
and levels are **on**: the OCR engine is preloaded at startup (one-time ~1.7 s
before capture), and each read is paced 3 s apart (a read costs ~0.8 s of CPU
with the game running) so the loop stays at ~8 fps. Other knobs in
`configs/settings.yaml`:

- `perception.yolo.imgsz: 640` — ~40 ms/frame (~20 fps) but mAP50 drops to 0.91.
- `perception.yolo.device: cuda, imgsz: 640` — ~12 ms/frame if the game is
  GPU-idle or FPS-capped; otherwise highly variable.
- `perception.ocr: false` — reaction-only targeting if you want the last bit
  of frame rate (names/levels then stay unset).

## Tools

```powershell
python tools/collect_data.py --minutes 1 --interval 0.5   # capture frames + manifest (1280x544, into frames/source/)
python tools/resize_frames.py                             # re-size existing frames/ to 1280x544
python tools/validate_model.py                            # best.pt metrics + overlay review (val_review.html)
python tools/replay.py                                    # offline replay harness
```

## Spec-driven workflow

- `/openspec-propose "implement nameplate detection"` -> proposal, specs, design, tasks
- `/openspec-apply-change` -> implement the tasks
- `/openspec-archive-change` -> archive and update canonical specs

## Safety / scope

- Target game: **World of Warcraft: Forever** (official Blizzard release, level 60).
- `safety.dry_run` defaults to **true**; live input must be opted into explicitly.
- v0 is **perception-only**: read-only observation of the game window. No input,
  no process-memory reads, no network interception.
- Sending input to an official server is a separate, explicitly opt-in decision
  and is not part of v0.
- `safety.kill_hotkey` is reserved for a global panic stop (not yet wired).
