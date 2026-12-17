"""Tests for the grabber's pacing-independent parts: region tracking, bettercam mapping."""

from __future__ import annotations

import time

import numpy as np

from wowbot.capture.grabber import (
    REGION_RECHECK_S,
    BettercamGrabber,
    _ThreadedGrabber,
    dxgi_output_index,
)
from wowbot.config import CaptureConfig


class _Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_fixed_and_monitor_regions() -> None:
    assert _ThreadedGrabber(CaptureConfig(region=None)).current_region() is None
    fixed = _ThreadedGrabber(CaptureConfig(region=(10, 20, 300, 200)))
    assert fixed.current_region() == (10, 20, 300, 200)


def test_window_region_rechecked_periodically() -> None:
    clock = _Clock()
    answers = [(0, 0, 3440, 1440), (50, 60, 1920, 1080)]
    calls: list[int] = []

    def resolver():
        calls.append(1)
        return answers[min(len(calls), len(answers)) - 1]

    grabber = _ThreadedGrabber(
        CaptureConfig(region="window"), region_resolver=resolver, clock=clock
    )
    assert grabber.current_region() == (0, 0, 3440, 1440)
    clock.now += REGION_RECHECK_S / 2
    assert grabber.current_region() == (0, 0, 3440, 1440)  # cached
    assert len(calls) == 1
    clock.now += REGION_RECHECK_S
    assert grabber.current_region() == (50, 60, 1920, 1080)  # window moved
    assert len(calls) == 2


def test_window_not_found_falls_back_to_monitor() -> None:
    grabber = _ThreadedGrabber(CaptureConfig(region="window"), region_resolver=lambda: None)
    assert grabber.current_region() is None


class _CountingGrabber(_ThreadedGrabber):
    def _grab(self, handle, region):
        return np.zeros((4, 4, 4), dtype=np.uint8)


def test_capture_is_paced_by_target_fps() -> None:
    grabber = _CountingGrabber(CaptureConfig(target_fps=20))
    grabber.start()
    time.sleep(0.5)
    grabber.stop()
    # ~10 grabs in 0.5 s at 20 fps; nowhere near a free-running loop.
    assert 5 <= grabber.grabs <= 14
    assert grabber.latest() is not None


def test_bettercam_region_is_monitor_relative() -> None:
    grabber = BettercamGrabber.__new__(BettercamGrabber)  # skip DXGI init
    grabber._origin = (1920, 0)  # second monitor right of a 1920 px primary
    grabber._size = (3440, 1440)
    assert grabber.monitor_region(None) is None
    assert grabber.monitor_region((2000, 100, 1600, 900)) == (80, 100, 1680, 1000)
    # Clipped to the output; a window on another monitor -> whole output.
    assert grabber.monitor_region((5000, 0, 800, 600)) == (3080, 0, 3440, 600)
    assert grabber.monitor_region((0, 0, 800, 600)) is None


# The live layout on the operator's PC: 3440x1440 primary (the game) and a
# 1920x1080 secondary, enumerated in the opposite order by mss and DXGI.
_TWO_OUTPUTS = (
    "Device[0] Output[0]: Res:(3440, 1440) Rot:0 Primary:True\n"
    "Device[0] Output[1]: Res:(1920, 1080) Rot:0 Primary:False\n"
)


def test_dxgi_output_matches_geometry_not_monitor_index() -> None:
    # `monitor - 1` returned output 1 for mss monitor 2, i.e. the secondary
    # screen: the bug the live bettercam test caught.
    assert dxgi_output_index(_TWO_OUTPUTS, (0, 0, 3440, 1440)) == 0
    assert dxgi_output_index(_TWO_OUTPUTS, (3440, 84, 1920, 1080)) == 1
    assert dxgi_output_index(_TWO_OUTPUTS, (0, 0, 3440, 1440)) != max(0, 2 - 1)


def test_dxgi_output_equal_resolutions_use_the_primary_flag() -> None:
    twins = (
        "Device[0] Output[0]: Res:(1920, 1080) Rot:0 Primary:False\n"
        "Device[0] Output[1]: Res:(1920, 1080) Rot:0 Primary:True\n"
    )
    # The primary display always sits at virtual (0, 0).
    assert dxgi_output_index(twins, (0, 0, 1920, 1080)) == 1
    assert dxgi_output_index(twins, (1920, 0, 1920, 1080)) == 0


def test_dxgi_output_only_considers_the_requested_device() -> None:
    two_devices = (
        "Device[0] Output[0]: Res:(3440, 1440) Rot:0 Primary:True\n"
        "Device[1] Output[0]: Res:(3440, 1440) Rot:0 Primary:False\n"
    )
    assert dxgi_output_index(two_devices, (0, 0, 3440, 1440), device_idx=0) == 0
    assert dxgi_output_index(two_devices, (0, 0, 3440, 1440), device_idx=1) == 0


def test_dxgi_output_unknown_resolution_fails_loudly() -> None:
    import pytest

    with pytest.raises(RuntimeError, match="no output is 800x600"):
        dxgi_output_index(_TWO_OUTPUTS, (0, 0, 800, 600))
