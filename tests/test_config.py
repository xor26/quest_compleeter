from wowbot.config import Settings, load_config


def test_defaults_are_safe() -> None:
    settings = Settings()
    assert settings.safety.dry_run is True
    assert settings.perception.detector == "nameplates"
    assert settings.perception.ocr is True
    assert settings.perception.yolo.imgsz == 960
    assert len(settings.control.keybinds.rotation) == 3


def test_load_from_file(tmp_path) -> None:
    path = tmp_path / "settings.yaml"
    path.write_text("safety:\n  dry_run: false\n", encoding="utf-8")
    settings = load_config(path)
    assert settings.safety.dry_run is False
    # Unspecified sections fall back to defaults.
    assert settings.capture.backend == "mss"
