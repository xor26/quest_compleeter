"""Safety controls: arming, pause, stops, limits, key release, hotkeys."""

from __future__ import annotations

import threading
import time

import pytest
from pydantic import ValidationError

from wowbot.brain.policy import Action
from wowbot.config import ControlConfig, SafetyConfig, Settings
from wowbot.control.hotkeys import HotkeyListener
from wowbot.control.input import InputController
from wowbot.control.safety import Safety


class FakeClock:
    def __init__(self, now: float = 100.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class FakeBackend:
    def __init__(self) -> None:
        self.events: list[tuple[str, str]] = []
        self.lock = threading.Lock()

    def keyDown(self, key: str) -> None:
        with self.lock:
            self.events.append(("down", key))

    def keyUp(self, key: str) -> None:
        with self.lock:
            self.events.append(("up", key))

    def down_keys(self) -> set[str]:
        held: set[str] = set()
        with self.lock:
            for kind, key in self.events:
                (held.add if kind == "down" else held.discard)(key)
        return held


def live_safety(clock=None, **overrides) -> Safety:
    cfg = SafetyConfig(dry_run=False, **overrides)
    return Safety(cfg, clock=clock) if clock else Safety(cfg)


def make_controller(safety: Safety, backend: FakeBackend) -> InputController:
    return InputController(
        ControlConfig(key_hold_ms=(40, 40)),
        safety,
        window_title=None,
        require_foreground=False,
        backend_factory=lambda: backend,
    )


def wait_until(predicate, timeout: float = 1.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


# -- config ------------------------------------------------------------------


def test_safety_defaults() -> None:
    cfg = Settings().safety
    assert cfg.dry_run is True
    assert cfg.kill_hotkey == "f12"
    assert cfg.pause_hotkey == "f11"
    assert cfg.max_runtime_min == 30
    assert cfg.max_actions_per_min == 120
    assert cfg.stale_capture_s == 5.0


@pytest.mark.parametrize(
    "bad",
    [
        {"max_runtime_min": 0},
        {"max_actions_per_min": 0},
        {"stale_capture_s": -1},
        {"kill_hotkey": "  "},
    ],
)
def test_invalid_safety_values_rejected(bad) -> None:
    with pytest.raises(ValidationError):
        SafetyConfig(**bad)


def test_shipped_settings_load() -> None:
    from wowbot.config import load_config

    cfg = load_config("configs/settings.yaml").safety
    assert cfg.pause_hotkey == "f11"
    assert cfg.dry_run is True


# -- Safety core -------------------------------------------------------------


def test_dry_run_never_allows_input_and_ignores_pause() -> None:
    safety = Safety(SafetyConfig())
    assert safety.mode() == "DRY-RUN"
    safety.toggle_pause()
    assert not safety.allows_input()


def test_live_starts_paused_and_pause_hotkey_arms() -> None:
    safety = live_safety()
    assert safety.mode() == "PAUSED"
    assert not safety.allows_input()
    safety.toggle_pause()
    assert safety.mode() == "LIVE"
    assert safety.allows_input()
    safety.toggle_pause()
    assert not safety.allows_input()


def test_stop_suppresses_input_and_keeps_first_reason() -> None:
    safety = live_safety()
    safety.toggle_pause()
    safety.request_stop("kill hotkey (f12)")
    safety.request_stop("later")
    assert not safety.allows_input()
    assert safety.stop_reason == "kill hotkey (f12)"
    safety.toggle_pause()  # cannot re-arm after a stop
    assert not safety.allows_input()


def test_runtime_cap_stops_even_in_dry_run() -> None:
    clock = FakeClock()
    safety = Safety(SafetyConfig(max_runtime_min=1), clock=clock)
    clock.now += 59
    assert safety.check()
    clock.now += 1
    assert not safety.check()
    assert "max_runtime_min" in safety.stop_reason


def test_start_resets_clocks() -> None:
    clock = FakeClock()
    safety = live_safety(clock, max_runtime_min=1, stale_capture_s=5)
    clock.now += 30  # model loading before capture starts
    safety.start()
    clock.now += 40
    safety.note_frame()
    assert safety.check()


def test_stale_capture_stops_live_only() -> None:
    clock = FakeClock()
    live = live_safety(clock, stale_capture_s=5)
    dry = Safety(SafetyConfig(stale_capture_s=5), clock=clock)
    clock.now += 4
    live.note_frame()
    clock.now += 4.9
    assert live.check()
    clock.now += 0.2
    assert not live.check()
    assert "stale_capture_s" in live.stop_reason
    assert dry.check()


def test_action_rate_limit_stops() -> None:
    clock = FakeClock()
    safety = live_safety(clock, max_actions_per_min=3)
    for _ in range(3):
        safety.record_action()
        clock.now += 1
    assert not safety.stop_requested
    safety.record_action()
    assert safety.stop_requested
    assert "max_actions_per_min" in safety.stop_reason


def test_action_rate_window_slides() -> None:
    clock = FakeClock()
    safety = live_safety(clock, max_actions_per_min=3)
    for _ in range(10):
        safety.record_action()
        clock.now += 21  # never more than 3 within 60 s
    assert not safety.stop_requested


def test_refuse_live_drops_to_dry_run() -> None:
    safety = live_safety()
    safety.refuse_live("no global kill hotkey")
    safety.toggle_pause()
    assert safety.mode() == "DRY-RUN"
    assert not safety.allows_input()


# -- InputController ---------------------------------------------------------


def test_no_input_while_paused_or_dry_run() -> None:
    backend = FakeBackend()
    for safety in (Safety(SafetyConfig()), live_safety()):
        controller = make_controller(safety, backend)
        assert controller.perform(Action(key="1", hold_ms=40)) is False
    assert backend.events == []


def test_press_does_not_block_and_releases_on_time() -> None:
    backend = FakeBackend()
    safety = live_safety()
    safety.toggle_pause()
    controller = make_controller(safety, backend)
    started = time.monotonic()
    assert controller.hold("w", 150)
    assert time.monotonic() - started < 0.05  # the loop is not held up
    assert backend.down_keys() == {"w"}
    assert wait_until(lambda: backend.down_keys() == set())
    assert time.monotonic() - started >= 0.14
    controller.close()


def test_kill_releases_held_keys_immediately() -> None:
    backend = FakeBackend()
    safety = live_safety()
    safety.toggle_pause()
    controller = make_controller(safety, backend)
    controller.hold("w", 10_000)
    controller.hold("a", 10_000)
    assert backend.down_keys() == {"w", "a"}
    safety.request_stop("kill hotkey (f12)")  # e.g. from the hotkey thread
    assert backend.down_keys() == set()
    assert controller.perform(Action(key="1", hold_ms=40)) is False
    controller.close()


def test_pause_releases_held_keys() -> None:
    backend = FakeBackend()
    safety = live_safety()
    safety.toggle_pause()
    controller = make_controller(safety, backend)
    controller.hold("w", 10_000)
    safety.toggle_pause()
    assert backend.down_keys() == set()
    controller.close()


def test_exception_path_releases_keys() -> None:
    """The loop's finally calls close(): a crash mid-hold leaves nothing down."""
    backend = FakeBackend()
    safety = live_safety()
    safety.toggle_pause()
    controller = make_controller(safety, backend)
    with pytest.raises(RuntimeError):
        try:
            controller.hold("w", 10_000)
            raise RuntimeError("detector crashed")
        finally:
            controller.close()
    assert backend.down_keys() == set()


def test_sent_presses_count_towards_rate_limit() -> None:
    backend = FakeBackend()
    safety = live_safety(max_actions_per_min=2)
    safety.toggle_pause()
    controller = make_controller(safety, backend)
    for key in ("1", "2", "3"):
        controller.hold(key, 10_000)
    assert safety.stop_requested
    assert backend.down_keys() == set()
    controller.close()


def test_held_key_is_not_pressed_twice() -> None:
    backend = FakeBackend()
    safety = live_safety()
    safety.toggle_pause()
    controller = make_controller(safety, backend)
    assert controller.hold("w", 10_000)
    assert not controller.hold("w", 10_000)
    assert backend.events.count(("down", "w")) == 1
    controller.close()


def test_movement_hold_extends_a_held_key() -> None:
    backend = FakeBackend()
    safety = live_safety(max_actions_per_min=1)
    safety.toggle_pause()
    controller = make_controller(safety, backend)
    started = time.monotonic()
    assert controller.perform(Action(key="w", hold_ms=100, move=True))
    time.sleep(0.06)
    assert controller.perform(Action(key="w", hold_ms=150, move=True))  # extend, no key event
    assert backend.events.count(("down", "w")) == 1
    assert not safety.stop_requested  # the extension is not a second action
    assert wait_until(lambda: backend.down_keys() == set())
    assert time.monotonic() - started >= 0.18  # released after the extension, not the first hold
    controller.close()


def test_zero_movement_hold_releases_at_once() -> None:
    backend = FakeBackend()
    safety = live_safety()
    safety.toggle_pause()
    controller = make_controller(safety, backend)
    controller.perform(Action(key="w", hold_ms=10_000, move=True))
    assert controller.perform(Action(key="w", hold_ms=0, move=True))
    assert wait_until(lambda: backend.down_keys() == set())
    # A 0 ms hold of a key that is not down sends nothing.
    assert not controller.perform(Action(key="s", hold_ms=0, move=True))
    assert ("down", "s") not in backend.events
    controller.close()


# -- hotkeys -----------------------------------------------------------------


class FakeKeyboard:
    """Just enough of ``pynput.keyboard`` for HotkeyListener."""

    class Key:
        def __class_getitem__(cls, name):
            return {"f11": "Key.f11", "f12": "Key.f12"}[name]

    class KeyCode:
        @staticmethod
        def from_char(char):
            return f"char:{char}"

    class Listener:
        last = None

        def __init__(self, on_press) -> None:
            self.on_press = on_press
            self.daemon = False
            self.started = False
            self.stopped = False
            FakeKeyboard.Listener.last = self

        def start(self) -> None:
            self.started = True

        def stop(self) -> None:
            self.stopped = True


def test_hotkeys_dispatch_kill_and_pause() -> None:
    safety = live_safety()
    listener = HotkeyListener(
        "f12", "f11",
        on_kill=lambda: safety.request_stop("kill hotkey (f12)"),
        on_pause=safety.toggle_pause,
        keyboard_module=FakeKeyboard,
    )
    assert listener.start()
    hook = FakeKeyboard.Listener.last
    hook.on_press("Key.f11")
    assert safety.allows_input()
    hook.on_press("char:x")  # unrelated keys do nothing
    assert safety.allows_input()
    hook.on_press("Key.f12")
    assert safety.stop_requested
    listener.stop()
    assert hook.stopped


def test_hotkey_failure_is_reported_not_raised() -> None:
    listener = HotkeyListener(
        "no_such_key", "f11", on_kill=lambda: None, on_pause=lambda: None,
        keyboard_module=FakeKeyboard,
    )
    assert listener.start() is False
    assert not listener.running
