"""GCD gating and hostile-only engagement: RotationPolicy + Brain states."""

from wowbot.brain.fsm import Brain, State
from wowbot.brain.policy import RotationPolicy
from wowbot.brain.state import GameState
from wowbot.config import ControlConfig, Keybinds, Settings
from wowbot.perception.types import Target


class FakeClock:
    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def make_policy(keys: tuple[str, ...] = ("1", "2", "3"), gcd_ms: int = 1500):
    cfg = ControlConfig(keybinds=Keybinds(rotation=list(keys)), gcd_ms=gcd_ms)
    clock = FakeClock()
    return RotationPolicy(cfg, clock=clock), clock


def make_brain(clock: FakeClock) -> Brain:
    brain = Brain(Settings())
    brain.policy = RotationPolicy(Settings().control, clock=clock)
    return brain


def hostile() -> Target:
    return Target(bbox=(10, 10, 50, 12), reaction="hostile")


def friendly() -> Target:
    return Target(bbox=(10, 10, 50, 12), reaction="friendly")


# --- RotationPolicy: the GCD gate -------------------------------------------


def test_first_action_emits_immediately() -> None:
    policy, _ = make_policy()
    action = policy.next_action(GameState(timestamp=0.0))
    assert action is not None
    assert action.key == "1"
    assert action.reason == "rotation"


def test_gated_frames_emit_nothing_and_do_not_advance_key() -> None:
    policy, clock = make_policy()
    first = policy.next_action(GameState(timestamp=0.0))
    assert first is not None and first.key == "1"

    clock.now = 1.49  # inside the cooldown (pad can extend to 1.65)
    assert policy.gated
    assert policy.next_action(GameState(timestamp=clock.now)) is None

    clock.now = 1.65  # past the pad: next key is due
    assert not policy.gated
    second = policy.next_action(GameState(timestamp=clock.now))
    assert second is not None
    assert second.key == "2"  # gated frames did not consume a key


def test_key_cycles_in_order_across_emissions() -> None:
    policy, clock = make_policy()
    keys = []
    for i in range(4):
        clock.now = i * 2.0  # well past any pad
        action = policy.next_action(GameState(timestamp=clock.now))
        assert action is not None
        keys.append(action.key)
    assert keys == ["1", "2", "3", "1"]


def test_pad_never_fires_early() -> None:
    policy, _ = make_policy(gcd_ms=1500)
    policy.next_action(GameState(timestamp=0.0))
    assert 1.5 <= policy.ready_at <= 1.65


def test_empty_rotation_never_emits() -> None:
    policy, _ = make_policy(keys=())
    assert policy.next_action(GameState(timestamp=0.0)) is None
    assert not policy.gated  # nothing was scheduled


# --- Brain: idle / cast / gcd_wait ------------------------------------------


def test_brain_no_targets_is_idle() -> None:
    brain = make_brain(FakeClock())
    gs = GameState(timestamp=0.0)
    assert brain.tick(gs) is None
    assert brain.state is State.IDLE
    assert gs.gcd_ready_at == 0.0


def test_brain_ignores_friendly_targets() -> None:
    brain = make_brain(FakeClock())
    gs = GameState(timestamp=0.0, targets=[friendly()])
    assert brain.tick(gs) is None
    assert brain.state is State.IDLE
    assert gs.target is None  # never engages a friend


def test_brain_casts_when_hostile_and_ready() -> None:
    clock = FakeClock()
    brain = make_brain(clock)
    target = hostile()
    gs = GameState(timestamp=0.0, targets=[target])
    action = brain.tick(gs)
    assert action is not None and action.key == "1"
    assert brain.state is State.CAST
    assert gs.target is target
    assert gs.gcd_ready_at == brain.policy.ready_at  # post-emission truth


def test_brain_reports_gcd_wait_while_gated() -> None:
    clock = FakeClock()
    brain = make_brain(clock)
    first = brain.tick(GameState(timestamp=0.0, targets=[hostile()]))
    assert first is not None

    clock.now = 1.0  # hostile still on screen, cooldown still open
    gs = GameState(timestamp=1.0, targets=[hostile()])
    assert brain.tick(gs) is None
    assert brain.state is State.GCD_WAIT
