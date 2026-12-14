"""Typed configuration loaded from ``configs/settings.yaml``.

Keeping the schema in pydantic means a YAML typo (a threshold spelled wrong, a
string where a number belongs) fails loudly at startup instead of silently
disabling part of the pipeline.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field


class CaptureConfig(BaseModel):
    backend: Literal["mss", "bettercam"] = "mss"
    monitor: int = 1
    region: tuple[int, int, int, int] | None = None
    target_fps: int = 60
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
    imgsz: int = Field(default=960, gt=0)


class PerceptionConfig(BaseModel):
    detector: Literal["nameplates", "yolo"] = "nameplates"
    nameplates: NameplateConfig = Field(default_factory=NameplateConfig)
    yolo: YoloConfig = Field(default_factory=YoloConfig)
    # Name/level OCR is enabled; the loop preloads the engine before capture so
    # its one-time cost cannot stall the first frames. Set false to skip OCR.
    ocr: bool = True


class Keybinds(BaseModel):
    target: str = "tab"
    rotation: list[str] = Field(default_factory=lambda: ["1", "2", "3"])


class ControlConfig(BaseModel):
    keybinds: Keybinds = Field(default_factory=Keybinds)
    key_hold_ms: tuple[int, int] = (40, 90)
    reaction_ms: tuple[int, int] = (120, 220)
    gcd_ms: int = 1500
    jitter_sigma: float = 0.25


class SafetyConfig(BaseModel):
    dry_run: bool = True
    kill_hotkey: str = "f12"
    max_runtime_min: int = 30


class TelemetryConfig(BaseModel):
    enabled: bool = True
    dir: str = "data/telemetry"


class Settings(BaseModel):
    capture: CaptureConfig = Field(default_factory=CaptureConfig)
    window: WindowConfig = Field(default_factory=WindowConfig)
    perception: PerceptionConfig = Field(default_factory=PerceptionConfig)
    control: ControlConfig = Field(default_factory=ControlConfig)
    safety: SafetyConfig = Field(default_factory=SafetyConfig)
    telemetry: TelemetryConfig = Field(default_factory=TelemetryConfig)


def load_config(path: str | Path = "configs/settings.yaml") -> Settings:
    """Load and validate settings from a YAML file."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return Settings.model_validate(raw)
