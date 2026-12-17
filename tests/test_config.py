from wowbot.config import Settings, load_config


def test_defaults_are_safe() -> None:
    settings = Settings()
    assert settings.safety.dry_run is True
    assert settings.perception.detector == "nameplates"
    assert settings.perception.ocr is True
    assert settings.perception.yolo.imgsz == 960
    assert len(settings.control.keybinds.rotation) == 3
    assert settings.perception.yolo.threads == 8
    assert settings.perception.ocr_threads == 1
    assert settings.perception.ocr_mode == "full"
    assert settings.capture.target_fps == 20
    assert settings.preview.fps == 15.0


def test_rect_imgsz_and_window_region(tmp_path) -> None:
    path = tmp_path / "settings.yaml"
    path.write_text(
        "capture:\n  region: window\nperception:\n  yolo:\n    imgsz: [416, 960]\n",
        encoding="utf-8",
    )
    settings = load_config(path)
    assert settings.capture.region == "window"
    assert settings.perception.yolo.imgsz == (416, 960)


def test_invalid_perf_values_rejected() -> None:
    import pytest
    from pydantic import ValidationError

    for bad in ({"perception": {"yolo": {"imgsz": 0}}},
                {"perception": {"yolo": {"threads": 0}}},
                {"perception": {"ocr_mode": "turbo"}},
                {"capture": {"region": "screen"}}):
        with pytest.raises(ValidationError):
            Settings.model_validate(bad)


def test_load_from_file(tmp_path) -> None:
    path = tmp_path / "settings.yaml"
    path.write_text("safety:\n  dry_run: false\n", encoding="utf-8")
    settings = load_config(path)
    assert settings.safety.dry_run is False
    # Unspecified sections fall back to defaults.
    assert settings.capture.backend == "mss"
