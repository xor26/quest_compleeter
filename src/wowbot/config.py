"""Typed configuration loaded from ``configs/settings.yaml``.

Keeping the schema in pydantic means a YAML typo (a threshold spelled wrong, a
string where a number belongs) fails loudly at startup instead of silently
disabling part of the pipeline.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator


class CaptureConfig(BaseModel):
    backend: Literal["mss", "bettercam"] = "mss"
    monitor: int = 1
    # [left, top, width, height] in screen px, "window" = the client area of
    # ``window.title`` (resolved at start and re-checked), or null = whole monitor.
    region: tuple[int, int, int, int] | Literal["window"] | None = None
    # Capture runs on its own thread; anything far above the loop rate is
    # wasted BitBlt work (a 3440x1440 grab is ~20 MB), so pace it to demand.
    target_fps: int = Field(default=20, gt=0)
    downscale: float = 1.0


class WindowConfig(BaseModel):
    title: str = "World of Warcraft"
    require_foreground: bool = True


class NameplateConfig(BaseModel):
    hsv_lower: tuple[int, int, int] = (0, 120, 90)
    hsv_upper: tuple[int, int, int] = (12, 255, 255)
    min_aspect: float = 3.5
    max_aspect: float = 9.0
    min_area: int = 400
    max_area: int = 40000
    min_fill: float = 0.55
    persist_frames: int = 3
    persist_window: int = 5


class YoloConfig(BaseModel):
    model_path: str = "models/nameplate.pt"
    confidence: float = 0.4
    device: str = "cpu"
    # Explicit inference size: leaving this to ultralytics uses the model's
    # native 1280, which is ~10x slower when the game occupies the GPU.
    # An int is the input *width*: the height follows the frame's aspect,
    # rounded up to the model stride (3440x1440 @ 960 -> 960x416). [h, w]
    # pins both, which a fixed-shape exported model requires.
    imgsz: int | tuple[int, int] = 960
    # Intra-op compute threads for inference. The game, the detector and OCR
    # share the CPU; letting each runtime spawn one thread per core
    # oversubscribes it. null = the runtime's own default (all cores).
    threads: int | None = Field(default=4, gt=0)

    @field_validator("imgsz")
    @classmethod
    def _positive_imgsz(cls, value: int | tuple[int, int]) -> int | tuple[int, int]:
        sizes = (value,) if isinstance(value, int) else value
        if any(v <= 0 for v in sizes):
            raise ValueError("imgsz must be positive")
        return value


class PerceptionConfig(BaseModel):
    detector: Literal["nameplates", "yolo"] = "nameplates"
    nameplates: NameplateConfig = Field(default_factory=NameplateConfig)
    yolo: YoloConfig = Field(default_factory=YoloConfig)
    # Name/level OCR is enabled; the loop preloads the engine before capture so
    # its one-time cost cannot stall the first frames. Set false to skip OCR.
    ocr: bool = True
    # onnxruntime threads for the OCR engine. Reads are paced seconds apart,
    # so one thread is plenty and leaves the cores to the game and the detector.
    ocr_threads: int = Field(default=1, gt=0)
    # full = stock RapidOCR det+cls+rec over the plate region (the detector
    #        enlarges the crop to >= 736 px short side: ~0.6 s per read);
    # fast = same pipeline, detector capped by the long side and no angle
    #        classifier (~4x cheaper, same text on synthetic plates);
    # rec  = recognition only on fixed name/badge strips (cheapest, geometry
    #        still experimental). Switch only after tools/review_classification.py
    #        shows names/levels read at least as well as `full`.
    ocr_mode: Literal["full", "fast", "rec"] = "full"


class Keybinds(BaseModel):
    target: str = "tab"
    rotation: list[str] = Field(default_factory=lambda: ["1", "2", "3"])


class ControlConfig(BaseModel):
    keybinds: Keybinds = Field(default_factory=Keybinds)
    key_hold_ms: tuple[int, int] = (40, 90)
    reaction_ms: tuple[int, int] = (120, 220)
    gcd_ms: int = 1500
    jitter_sigma: float = 0.25


class CombatKeys(BaseModel):
    bear_form: str = "9"  # toggles: pressed in bear form it returns to caster
    faerie_fire: str = "x"
    maul: str = "1"
    rejuvenation: str = "q"
    regrowth: str = "e"
    clear_target: str = "escape"


class EmergencyConfig(BaseModel):
    key: str | None = None  # spell or potion usable in bear form; None = off
    below_hp: float = Field(default=35, gt=0, le=100)
    cooldown_s: float = Field(default=180, ge=0)  # the brain won't press it again before this


class LootConfig(BaseModel):
    key: str | None = None  # "Interact with target"; needs auto-loot on; None = off
    wait_s: float = Field(default=1.5, ge=0)


class RestConfig(BaseModel):
    eat_key: str | None = None  # None = never eat
    drink_key: str | None = None  # None = never drink
    eat_below_hp: float = Field(default=50, gt=0, le=100)
    drink_below_mana: float = Field(default=40, gt=0, le=100)
    until_hp: float = Field(default=95, gt=0, le=100)
    until_mana: float = Field(default=95, gt=0, le=100)
    timeout_s: float = Field(default=30, gt=0)


class MovementConfig(BaseModel):
    """Error-driven facing and range steps in a fight. A key set to None turns that part off."""

    turn_left: str | None = "a"
    turn_right: str | None = "d"
    forward: str | None = "w"
    turn_step_ms: int = Field(default=250, gt=0)  # ~45 degrees at WoW's ~180 deg/s
    forward_step_ms: int = Field(default=500, gt=0)
    default_turn: Literal["left", "right"] = "left"  # when no hostile plate is on screen
    # Navigation also uses these (stuck recovery); strafe keys default to off
    # because Q and E are spells in the default combat keys.
    jump: str | None = "space"
    back: str | None = "s"
    strafe_left: str | None = None
    strafe_right: str | None = None


class CombatConfig(BaseModel):
    """Bear-only druid loop (openspec change add-combat-loop)."""

    # False keeps the old key cycle (control.keybinds.rotation). True needs the bridge.
    enabled: bool = False
    keys: CombatKeys = Field(default_factory=CombatKeys)
    # Out of combat after a fight, heal (caster form, Rejuvenation, Regrowth) below this.
    heal_below_hp: float = Field(default=70, gt=0, le=100)
    # Press Tab only while a hostile nameplate is visible.
    tab_needs_plate: bool = True
    regrowth_cast_ms: int = Field(default=2000, ge=0)
    form_timeout_s: float = Field(default=3.0, gt=0)
    fight_timeout_s: float = Field(default=60.0, gt=0)
    # After a kill: wait this long for combat to drop (else another mob is on us).
    after_fight_s: float = Field(default=4.0, gt=0)
    heal_timeout_s: float = Field(default=10.0, gt=0)
    emergency: EmergencyConfig = Field(default_factory=EmergencyConfig)
    loot: LootConfig = Field(default_factory=LootConfig)
    rest: RestConfig = Field(default_factory=RestConfig)
    movement: MovementConfig = Field(default_factory=MovementConfig)


class NavCalibrationConfig(BaseModel):
    hold_s: float = Field(default=3.0, gt=0)  # forward hold of one calibration move
    min_move_yd: float = Field(default=8.0, gt=0)  # less than this counts as blocked
    attempts: int = Field(default=3, ge=1)
    turn_ms: int = Field(default=500, gt=0)  # turn between attempts (~90 degrees)


class StuckConfig(BaseModel):
    window_s: float = Field(default=2.0, gt=0)
    min_move_yd: float = Field(default=1.0, gt=0)
    attempts: int = Field(default=5, ge=1)  # recovery steps without progress before giving up
    step_ms: int = Field(default=700, gt=0)  # strafe / back hold


class NavConfig(BaseModel):
    """Travel to a point or along a recorded route (openspec change add-navigation).

    Keys come from ``combat.movement``.
    """

    enabled: bool = False
    route: str | None = None  # name of data/routes/<name>.json
    goto: tuple[int, float, float] | None = None  # [map id, x, y], x and y 0..1 as /qcb shows / 100
    routes_dir: str = "data/routes"
    scale_file: str = "data/map_scale.json"
    run_speed: float = Field(default=7.0, gt=0)  # yd/s, caster and bear form
    turn_rate_deg: float = Field(default=180.0, gt=0)  # keyboard turn speed, deg/s
    map_aspect: float = Field(default=1.5, gt=0)  # map width / height in yards when unmeasured
    default_map_yd: float = Field(default=1500.0, gt=0)  # map width guess before calibration
    arrival_yd: float = Field(default=3.0, gt=0)  # the point / last waypoint
    waypoint_yd: float = Field(default=5.0, gt=0)  # intermediate waypoints
    forward_hold_ms: int = Field(default=1000, gt=0)
    facing_probe_ms: int = Field(default=1000, gt=0)
    resume_lookahead: int = Field(default=5, ge=1)
    calibration: NavCalibrationConfig = Field(default_factory=NavCalibrationConfig)
    stuck: StuckConfig = Field(default_factory=StuckConfig)

    @model_validator(mode="after")
    def _one_target(self) -> NavConfig:
        if self.route is not None and self.goto is not None:
            raise ValueError("nav.route and nav.goto are exclusive: set one")
        return self


class SafetyConfig(BaseModel):
    dry_run: bool = True
    # Global hotkeys, heard even while the game has focus. Names are pynput
    # key names ("f12", "pause", "scroll_lock") or a single character.
    kill_hotkey: str = "f12"
    pause_hotkey: str = "f11"
    # The loop stops after this many minutes, live or not.
    max_runtime_min: float = Field(default=30, gt=0)
    # Live-mode anomaly stops: more keypresses than this in any 60 s window
    # (rotation alone is ~40/min at a 1.5 s GCD), or no new captured frame for
    # this many seconds (the bot would otherwise act on a frozen picture).
    max_actions_per_min: int = Field(default=120, gt=0)
    stale_capture_s: float = Field(default=5.0, gt=0)

    @field_validator("kill_hotkey", "pause_hotkey")
    @classmethod
    def _hotkey_name(cls, value: str) -> str:
        value = value.strip().lower()
        if not value:
            raise ValueError("hotkey must not be empty")
        return value


class PreviewConfig(BaseModel):
    # The preview never needs to refresh faster than this; the loop skips
    # repaints in between (window events are still polled every iteration).
    fps: float = Field(default=15.0, gt=0)
    max_width: int = Field(default=1600, gt=0)


class WowConfig(BaseModel):
    # The bot plays one client: a 12.x client on the operator's own private server.
    # .toc Interface number of that client (its build varies by server);
    # required by tools/install_addon.py.
    interface: int | None = Field(default=None, gt=0)
    # Interface/AddOns of the client; used by tools/install_addon.py.
    addons_dir: str | None = None
    # Client language (names in offline data such as a quest database).
    locale: str = "enUS"


class BridgeConfig(BaseModel):
    """The QuestCompleeterBridge addon strip (addon/README.md)."""

    enabled: bool = False
    # Up to 8 spell names (as in the spellbook, client language) whose
    # cooldowns the addon reports, in rotation order.
    spells: list[str] = Field(default_factory=list, max_length=8)
    # A spell with no cooldown of its own, used to read the global cooldown.
    gcd_spell: str | None = None
    # Spell used for the target-in-range check; default: the first of ``spells``.
    range_spell: str | None = None
    block_px: int = Field(default=4, ge=1, le=16)
    offset: tuple[int, int] = (0, 0)  # strip offset from the top-left, screen px
    # Top-left area of the captured frame searched for the strip.
    search: tuple[int, int] = (400, 120)
    # Bridge is offline after this many consecutive frames without a valid
    # strip, or when the frame counter has not changed for stale_s seconds.
    offline_after_frames: int = Field(default=5, gt=0)
    stale_s: float = Field(default=1.0, gt=0)
    # The range of UnitHealthPercent / UnitPowerPercent (100 or 1); the
    # vitals colour curves span 0..this. /qcb prints the raw value.
    curve_full_scale: Literal[1, 100] = 100


class TelemetryConfig(BaseModel):
    """Session recorder (openspec change add-session-recorder)."""

    enabled: bool = True
    dir: str = "data/telemetry"
    # Frames saved per second; a tick with an action always saves its frame.
    frame_hz: float = Field(default=2.0, gt=0)
    # Frames stop (decisions continue) once a session's JPEGs reach this size.
    max_session_mb: float = Field(default=500, gt=0)
    jpeg_quality: int = Field(default=80, ge=1, le=100)
    scale: float = Field(default=0.5, gt=0, le=1)  # saved frame size vs the captured one
    # Frames waiting for the writer; more are dropped (and counted), never waited for.
    max_pending_frames: int = Field(default=8, gt=0)


class Settings(BaseModel):
    capture: CaptureConfig = Field(default_factory=CaptureConfig)
    window: WindowConfig = Field(default_factory=WindowConfig)
    perception: PerceptionConfig = Field(default_factory=PerceptionConfig)
    control: ControlConfig = Field(default_factory=ControlConfig)
    safety: SafetyConfig = Field(default_factory=SafetyConfig)
    preview: PreviewConfig = Field(default_factory=PreviewConfig)
    telemetry: TelemetryConfig = Field(default_factory=TelemetryConfig)
    wow: WowConfig = Field(default_factory=WowConfig)
    bridge: BridgeConfig = Field(default_factory=BridgeConfig)
    combat: CombatConfig = Field(default_factory=CombatConfig)
    nav: NavConfig = Field(default_factory=NavConfig)

    @model_validator(mode="after")
    def _combat_needs_bridge(self) -> Settings:
        if self.combat.enabled and not self.bridge.enabled:
            raise ValueError("combat.enabled needs bridge.enabled: the loop reads the game state from the bridge")
        if self.nav.enabled and not self.bridge.enabled:
            raise ValueError("nav.enabled needs bridge.enabled: position comes from the bridge")
        return self


def load_config(path: str | Path = "configs/settings.yaml") -> Settings:
    """Load and validate settings from a YAML file."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return Settings.model_validate(raw)
