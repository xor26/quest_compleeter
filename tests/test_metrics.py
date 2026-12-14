"""Tests for per-stage latency tracking."""

from __future__ import annotations

from wowbot.telemetry.metrics import LatencyTracker, percentile


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_percentile_nearest_rank() -> None:
    values = [5.0, 1.0, 4.0, 2.0, 3.0]
    assert percentile(values, 50) == 3.0
    assert percentile(values, 95) == 5.0
    assert percentile(values, 0) == 1.0
    assert percentile([], 50) == 0.0


def test_stages_keep_display_order_and_percentiles() -> None:
    tracker = LatencyTracker(clock=_Clock())
    for ms in range(1, 101):  # 1..100 ms
        tracker.record({"preview": 2.0, "infer": float(ms), "capture_age": 10.0})
    assert tracker.stages == ["capture_age", "infer", "preview"]
    assert tracker.p50("infer") == 50.0
    assert tracker.p95("infer") == 95.0
    assert tracker.last("infer") == 100.0
    assert tracker.hud_line() == "age 10 | infer 50 | prev 2 ms"


def test_unknown_stage_is_appended_after_known_ones() -> None:
    tracker = LatencyTracker(clock=_Clock())
    tracker.record({"custom": 1.0, "infer": 2.0})
    assert tracker.stages == ["infer", "custom"]


def test_fps_sampled_once_per_second_for_session_median() -> None:
    clock = _Clock()
    tracker = LatencyTracker(clock=clock)
    for rate in (8, 16, 4):  # three one-second windows (binary-exact steps)
        for _ in range(rate):
            clock.now += 1.0 / rate
            tracker.record({"infer": 1.0})
    assert len(tracker.fps_samples) == 3
    assert tracker.median_fps == 8.0


def test_summary_lists_every_stage() -> None:
    tracker = LatencyTracker(clock=_Clock())
    tracker.record({"infer": 90.0, "classify": 3.0})
    text = tracker.summary()
    assert "loop fps" in text
    assert "infer" in text and "classify" in text
    assert "90.0" in text
