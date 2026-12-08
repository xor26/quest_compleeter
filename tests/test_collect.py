import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

_TOOL_PATH = Path(__file__).resolve().parents[1] / "tools" / "collect_data.py"
_SPEC = importlib.util.spec_from_file_location("collect_data", _TOOL_PATH)
assert _SPEC is not None and _SPEC.loader is not None
collect_data = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(collect_data)


class _FakeGrabber:
    def __init__(self, image: np.ndarray) -> None:
        self._image = image

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def latest(self) -> tuple[np.ndarray, float]:
        return self._image, 0.0


def _black() -> np.ndarray:
    return np.zeros((360, 640, 4), dtype=np.uint8)


def _left_half_white() -> np.ndarray:
    image = _black()
    image[:, : image.shape[1] // 2] = 255
    return image


def _right_half_white() -> np.ndarray:
    image = _black()
    image[:, image.shape[1] // 2 :] = 255
    return image


def _capture(frames, tmp_path: Path, *, threshold: float = 0.02) -> tuple[int, int, int]:
    return collect_data.capture(
        frames,
        out_dir=tmp_path / "frames" / "source",
        manifest_path=tmp_path / "manifest.jsonl",
        root=tmp_path,
        session="test-session",
        dedup_threshold=threshold,
        start_time=0.0,
        expected_frames=100,
        frame_size=None,  # keep the fixture's native 640x360
    )


def _records(tmp_path: Path) -> list[dict]:
    manifest = tmp_path / "manifest.jsonl"
    return [
        json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()
    ]


# --- output layout: frames/source/ ------------------------------------------


def test_output_source_dir_only(tmp_path: Path) -> None:
    out_root = tmp_path / "frames"
    saved, skipped, failed = _capture(
        [_black(), _left_half_white(), _right_half_white()], tmp_path
    )
    assert (saved, skipped, failed) == (3, 0, 0)
    assert [p.name for p in out_root.iterdir()] == ["source"]
    pngs = sorted(p.name for p in out_root.rglob("*.png"))
    assert pngs == ["frame_000000.png", "frame_000001.png", "frame_000002.png"]


def test_output_sequence_continues_no_overwrite(tmp_path: Path) -> None:
    out_dir = tmp_path / "frames" / "source"
    out_dir.mkdir(parents=True)
    existing = out_dir / "frame_000042.png"
    existing.write_bytes(b"pre-existing frame")
    _capture([_black()], tmp_path)
    assert existing.read_bytes() == b"pre-existing frame"
    assert (out_dir / "frame_000043.png").is_file()
    assert not (out_dir / "frame_000000.png").exists()


def test_output_rejects_scenario_flag() -> None:
    with pytest.raises(SystemExit) as excinfo:
        collect_data.build_parser().parse_args(["--scenario", "combat"])
    assert excinfo.value.code != 0


def test_output_integrity_main_run(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(collect_data, "MssGrabber", lambda cfg: _FakeGrabber(_black()))
    monkeypatch.setattr(
        collect_data, "load_config", lambda path: SimpleNamespace(capture=None)
    )
    out_root = tmp_path / "frames"
    argv = ["--out", str(out_root), "--minutes", "0.002", "--interval", "0.005"]

    assert collect_data.main(argv) == 0
    source = out_root / "source"
    assert sorted(p.name for p in source.glob("*.png")) == ["frame_000000.png"]
    first_bytes = (source / "frame_000000.png").read_bytes()

    # A second run continues the sequence and never rewrites an existing frame.
    assert collect_data.main(argv) == 0
    assert (source / "frame_000000.png").read_bytes() == first_bytes
    assert sorted(p.name for p in source.glob("*.png")) == [
        "frame_000000.png",
        "frame_000001.png",
    ]
    assert [p.name for p in out_root.iterdir()] == ["source"]

    # Manifest lives next to the output root (project level), not inside it.
    assert (tmp_path / "manifest.jsonl").is_file()
    assert not (out_root / "manifest.jsonl").exists()

    out = capsys.readouterr().out
    assert "saved=1" in out
    assert "skipped=" in out
    assert "failed=0" in out


# --- near-duplicate suppression ----------------------------------------------


def test_dedup_identical_saved_once(tmp_path: Path) -> None:
    image = _black()
    assert _capture([image, image, image], tmp_path) == (1, 2, 0)


def test_dedup_changed_frame_saved(tmp_path: Path) -> None:
    frames = [
        _black(),
        _black(),
        _left_half_white(),
        _left_half_white(),
        _right_half_white(),
    ]
    assert _capture(frames, tmp_path) == (3, 2, 0)


def test_dedup_threshold_zero_disables(tmp_path: Path) -> None:
    image = _black()
    assert _capture([image, image, image], tmp_path, threshold=0.0) == (3, 0, 0)


# --- manifest -----------------------------------------------------------------


def test_manifest_one_record_per_frame(tmp_path: Path) -> None:
    saved, _, _ = _capture([_black(), _left_half_white(), _right_half_white()], tmp_path)
    assert saved == 3
    records = _records(tmp_path)
    assert len(records) == 3
    for record in records:
        assert set(record) == {"file", "ts", "session", "width", "height"}
        assert record["file"].startswith("frames/source/frame_")
        assert record["session"] == "test-session"
        assert (record["width"], record["height"]) == (640, 360)
        assert record["ts"]


def test_manifest_matches_files_on_disk(tmp_path: Path) -> None:
    _capture([_black(), _left_half_white(), _right_half_white()], tmp_path)
    recorded = {tmp_path / record["file"] for record in _records(tmp_path)}
    on_disk = set((tmp_path / "frames").rglob("*.png"))
    assert recorded == on_disk
    assert all(path.is_file() for path in recorded)


def test_manifest_kept_on_interrupt(tmp_path: Path) -> None:
    def frames_then_interrupt():
        yield _black()
        yield _left_half_white()
        raise KeyboardInterrupt

    assert _capture(frames_then_interrupt(), tmp_path) == (2, 0, 0)
    assert len(_records(tmp_path)) == 2


# --- save integrity and reporting ---------------------------------------------


def test_integrity_bad_output_path_exits_nonzero(tmp_path: Path, capsys) -> None:
    blocked = tmp_path / "not_a_directory"
    blocked.write_text("a file, not a directory", encoding="utf-8")
    exit_code = collect_data.main(["--out", str(blocked)])
    assert exit_code != 0
    err = capsys.readouterr().err
    assert str((blocked / "source").resolve()) in err
    assert not (blocked / "source").exists()
    assert blocked.is_file()
