"""Bear-only druid combat loop (openspec change add-combat-loop) with scripted bridge states."""

from __future__ import annotations

from dataclasses import replace

import pytest
from pydantic import ValidationError

from wowbot.brain.combat import CombatBrain, Phase
from wowbot.brain.fsm import Brain
from wowbot.brain.state import GameState
from wowbot.config import Settings
from wowbot.perception.bridge import PlayerState, TargetState
from wowbot.perception.types import Target

GCD = 1.65  # gcd_ms 1500 plus the largest pad


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


MOB = TargetState(
    dead=False, tapped_by_other=False, is_player=False, reaction=2,
    hp_pct=100.0, level=10, classification="normal",
)
DEAD_MOB = replace(MOB, dead=True, hp_pct=0.0)
FRIEND = replace(MOB, reaction=5)
TAPPED = replace(MOB, tapped_by_other=True)


def player(form: str | None = "caster", target: TargetState | None = None, **kw) -> PlayerState:
    base = PlayerState(
        client="modern", counter=0, hp_pct=100.0, level=10, in_combat=False, dead=False,
        ghost=False, power_pct=100, power_type="mana", casting=False, channeling=False,
        target=target, target_available=True, in_range=None, gcd_s=None, spells=(),
        map_x=None, map_y=None, zone_id=None, facing=None, ui_error=None, ui_error_seq=0,
        free_bag_slots=None, mana_pct=100.0, form=form,
    )
    return replace(base, **kw)


PLATE = [Target(bbox=(10, 10, 50, 12), reaction="hostile")]


def settings(**combat) -> Settings:
    return Settings.model_validate({"bridge": {"enabled": True}, "combat": {"enabled": True, **combat}})


class Rig:
    def __init__(self, **combat) -> None:
        self.clock = FakeClock()
        self.brain = CombatBrain(settings(**combat), clock=self.clock)
        self.keys: list[str] = []

    def frame(
        self, p: PlayerState | None, plates=PLATE, dt: float = GCD, width: int | None = 200
    ) -> str | None:
        """Advance the clock by ``dt`` and run one frame; returns the key sent, if any."""
        self.clock.now += dt
        gs = GameState(timestamp=self.clock.now, targets=list(plates), player=p, frame_width=width)
        action = self.brain.tick(gs)
        self.last = action
        if action is not None:
            self.keys.append(action.key)
            return action.key
        return None

    @property
    def phase(self) -> Phase:
        return self.brain.state


# -- one full fight ----------------------------------------------------------------


def test_full_fight_from_caster() -> None:
    r = Rig()
    assert r.frame(player(target=None)) == "tab"
    assert r.frame(player(target=MOB)) == "9"
    assert r.phase is Phase.BEAR
    bear = player(form="bear", target=MOB, power_type="rage")
    assert r.frame(bear) == "x"
    assert r.phase is Phase.FIGHT
    fighting = replace(bear, in_combat=True)
    assert [r.frame(fighting) for _ in range(3)] == ["1", "1", "1"]
    # Target dies: no key, then combat drops at 90 % HP -> next target.
    assert r.frame(replace(fighting, target=DEAD_MOB)) is None
    assert r.phase is Phase.AFTER_FIGHT
    after = replace(bear, target=DEAD_MOB, hp_pct=90.0)
    assert r.frame(after) == "escape"  # clears the corpse before Tab
    assert r.phase is Phase.ACQUIRE
    assert r.frame(replace(after, target=None)) == "tab"
    assert r.keys == ["tab", "9", "x", "1", "1", "1", "escape", "tab"]


def test_already_in_bear_skips_form_key() -> None:
    r = Rig()
    assert r.frame(player(form="bear", target=MOB)) == "x"


def test_one_key_per_gcd() -> None:
    r = Rig()
    assert r.frame(player(target=MOB), dt=0) == "9"
    bear = player(form="bear", target=MOB)
    # Frames inside the GCD send nothing.
    assert [r.frame(bear, dt=0.2) for _ in range(5)] == [None] * 5
    assert r.frame(bear, dt=0.65) == "x"


# -- targets -----------------------------------------------------------------------


@pytest.mark.parametrize("bad", [FRIEND, TAPPED, DEAD_MOB])
def test_invalid_target_is_cleared(bad: TargetState) -> None:
    r = Rig()
    assert r.frame(player(target=bad)) == "escape"
    assert r.phase is Phase.ACQUIRE
    assert "x" not in r.keys and "1" not in r.keys


def test_no_tab_without_hostile_plate() -> None:
    r = Rig()
    assert r.frame(player(target=None), plates=[]) is None
    friendly_plate = [Target(bbox=(1, 1, 5, 5), reaction="friendly")]
    assert r.frame(player(target=None), plates=friendly_plate) is None


def test_tab_without_plate_when_allowed() -> None:
    r = Rig(tab_needs_plate=False)
    assert r.frame(player(target=None), plates=[]) == "tab"


def test_custom_keys() -> None:
    r = Rig(keys={"bear_form": "f1", "faerie_fire": "f2"})
    assert r.frame(player(target=MOB)) == "f1"
    assert r.frame(player(form="bear", target=MOB)) == "f2"


# -- forms -------------------------------------------------------------------------


def test_form_change_lag_does_not_double_press() -> None:
    r = Rig(form_timeout_s=3)
    assert r.frame(player(target=MOB)) == "9"
    # Bridge still says caster for a while: no second press before the timeout.
    assert r.frame(player(target=MOB)) is None
    assert r.frame(player(target=MOB), dt=1.0) is None
    assert r.frame(player(target=MOB), dt=0.5) == "9"  # 3.15 s after the first


def test_client_without_form_assumes_one_press() -> None:
    r = Rig()
    assert r.frame(player(form=None, target=MOB)) == "9"
    assert r.frame(player(form=None, target=MOB)) == "x"
    fighting = player(form=None, target=MOB, in_combat=True)
    assert r.frame(fighting) == "1"
    assert r.frame(replace(fighting, target=DEAD_MOB)) is None
    # Out of combat at 50 %: one press back to caster, then the heals.
    low = player(form=None, target=None, hp_pct=50.0)
    assert r.frame(low) == "9"
    assert r.frame(low) == "q"
    assert r.frame(low) == "e"


# -- healing -----------------------------------------------------------------------


def _to_after_fight(r: Rig) -> None:
    r.frame(player(form="bear", target=MOB))
    r.frame(player(form="bear", target=MOB, in_combat=True))
    r.frame(player(form="bear", target=DEAD_MOB, in_combat=True))
    assert r.phase is Phase.AFTER_FIGHT
    r.keys.clear()


def test_low_health_heals_in_caster_form() -> None:
    r = Rig(regrowth_cast_ms=2000)
    _to_after_fight(r)
    low = player(form="bear", target=None, hp_pct=55.0)
    assert r.frame(low) == "9"
    assert r.phase is Phase.CASTER
    caster = replace(low, form="caster")
    assert r.frame(caster) == "q"
    assert r.frame(caster) == "e"
    assert r.phase is Phase.HEAL
    # Casting: no Tab until the cast is over.
    casting = replace(caster, casting=True)
    assert r.frame(casting, dt=1.0) is None
    assert r.frame(casting, dt=1.5) is None
    assert r.frame(caster, dt=0.2) == "tab"
    assert r.keys == ["9", "q", "e", "tab"]


def test_healthy_after_fight_takes_next_target() -> None:
    r = Rig()
    _to_after_fight(r)
    assert r.frame(player(form="bear", target=None, hp_pct=85.0)) == "tab"
    assert r.keys == ["tab"]


def test_threshold_is_configurable() -> None:
    r = Rig(heal_below_hp=90)
    _to_after_fight(r)
    assert r.frame(player(form="bear", target=None, hp_pct=85.0)) == "9"


def test_still_in_combat_goes_back_to_fight_in_bear() -> None:
    r = Rig(after_fight_s=4)
    _to_after_fight(r)
    hit = player(form="bear", target=None, hp_pct=40.0, in_combat=True)
    assert r.frame(hit, dt=2.0) is None
    assert r.phase is Phase.AFTER_FIGHT
    assert r.frame(hit, dt=2.0) == "tab"
    assert r.phase is Phase.ACQUIRE
    assert "9" not in r.keys


def test_attacked_while_healing_aborts_heal() -> None:
    r = Rig()
    _to_after_fight(r)
    low = player(form="caster", target=None, hp_pct=50.0)
    assert r.frame(low) == "q"
    assert r.frame(replace(low, in_combat=True, target=MOB)) == "9"  # back to bear
    assert "e" not in r.keys


def test_unknown_health_waits_then_skips_heal() -> None:
    r = Rig(after_fight_s=4)
    _to_after_fight(r)
    unknown = player(form="bear", target=None, hp_pct=None)
    assert r.frame(unknown, dt=1.0) is None
    assert r.phase is Phase.AFTER_FIGHT
    assert r.frame(unknown, dt=3.5) == "tab"


def test_heal_timeout() -> None:
    r = Rig(heal_timeout_s=10)
    _to_after_fight(r)
    low = player(form="caster", target=None, hp_pct=50.0)
    r.frame(low)
    r.frame(low)
    stuck = replace(low, casting=True)
    assert r.frame(stuck, dt=5) is None
    assert r.frame(stuck, dt=6) == "tab"


# -- timeouts, offline, death ------------------------------------------------------


def test_fight_timeout_clears_target() -> None:
    r = Rig(fight_timeout_s=10)
    r.frame(player(form="bear", target=MOB))
    fighting = player(form="bear", target=MOB, in_combat=True)
    for _ in range(5):
        assert r.frame(fighting) == "1"
    assert r.frame(fighting, dt=5) == "escape"
    assert r.phase is Phase.AFTER_FIGHT


def test_offline_sends_nothing_and_fight_continues() -> None:
    r = Rig()
    r.frame(player(form="bear", target=MOB))
    fighting = player(form="bear", target=MOB, in_combat=True)
    assert r.frame(fighting) == "1"
    assert [r.frame(None) for _ in range(3)] == [None] * 3
    assert r.phase is Phase.OFFLINE
    assert r.frame(fighting) == "1"
    assert r.phase is Phase.FIGHT


@pytest.mark.parametrize("flag", ["dead", "ghost"])
def test_dead_sends_nothing_then_restarts(flag: str) -> None:
    r = Rig()
    r.frame(player(form="bear", target=MOB))
    corpse = player(form="caster", target=MOB, in_combat=True, **{flag: True})
    assert [r.frame(corpse) for _ in range(3)] == [None] * 3
    assert r.phase is Phase.DEAD
    assert r.frame(player(target=None)) == "tab"


# -- config and Brain --------------------------------------------------------------


def test_combat_needs_bridge() -> None:
    with pytest.raises(ValidationError, match="bridge.enabled"):
        Settings.model_validate({"combat": {"enabled": True}})


def test_defaults_match_operator_keys() -> None:
    k = Settings().combat.keys
    assert (k.bear_form, k.faerie_fire, k.maul, k.rejuvenation, k.regrowth) == ("9", "x", "1", "q", "e")
    assert Settings().combat.heal_below_hp == 70
    assert Settings().combat.enabled is False


def test_brain_delegates_when_enabled() -> None:
    brain = Brain(settings())
    clock = FakeClock()
    brain.combat = CombatBrain(settings(), clock=clock)
    gs = GameState(timestamp=0.0, targets=PLATE, player=player(target=MOB))
    action = brain.tick(gs)
    assert action is not None and action.key == "9"
    assert brain.state is Phase.BEAR
    assert gs.gcd_ready_at > clock.now


def test_brain_keeps_old_cycle_when_disabled() -> None:
    brain = Brain(Settings())
    assert brain.combat is None
    action = brain.tick(GameState(timestamp=0.0, targets=PLATE))
    assert action is not None and action.key == "1"


# -- iteration 2: emergency ----------------------------------------------------------


def _fighting(r: Rig, **kw) -> PlayerState:
    """Put the rig into the fight phase and return a fighting player state."""
    r.frame(player(form="bear", target=MOB))
    assert r.phase is Phase.FIGHT
    return player(form="bear", target=MOB, in_combat=True, **kw)


def test_emergency_before_maul_then_cooldown() -> None:
    r = Rig(emergency={"key": "f", "below_hp": 35, "cooldown_s": 180}, fight_timeout_s=1000)
    fighting = _fighting(r)
    assert r.frame(fighting) == "1"
    low = replace(fighting, hp_pct=30.0)
    assert r.frame(low) == "f"
    assert r.frame(low) == "1"
    assert [r.frame(low) for _ in range(5)] == ["1"] * 5  # not again within the cooldown
    assert r.frame(low, dt=180) == "f"


def test_emergency_off_without_key() -> None:
    r = Rig()
    fighting = _fighting(r, hp_pct=10.0)
    assert [r.frame(fighting) for _ in range(3)] == ["1"] * 3


def test_emergency_while_pulling() -> None:
    r = Rig(emergency={"key": "f"})
    r.frame(player(target=MOB))  # bear key
    assert r.frame(player(form="bear", target=MOB, hp_pct=20.0)) == "f"
    assert r.phase is Phase.PULL
    assert r.frame(player(form="bear", target=MOB, hp_pct=20.0)) == "x"


# -- iteration 2: loot ---------------------------------------------------------------


def test_loot_after_kill_then_wait() -> None:
    r = Rig(loot={"key": "g", "wait_s": 1.5})
    fighting = _fighting(r)
    r.frame(fighting)
    assert r.frame(replace(fighting, target=DEAD_MOB)) is None
    corpse = player(form="bear", target=DEAD_MOB)
    assert r.frame(corpse) == "g"
    assert r.frame(corpse, dt=1.0) is None  # waiting for auto-loot
    assert r.frame(corpse, dt=0.7) == "escape"  # then on: healthy, clear corpse
    assert r.keys.count("g") == 1


def test_no_loot_while_still_in_combat() -> None:
    r = Rig(loot={"key": "g"}, after_fight_s=4)
    fighting = _fighting(r)
    r.frame(replace(fighting, target=DEAD_MOB))
    still = replace(fighting, target=DEAD_MOB)
    assert r.frame(still, dt=2) is None
    assert r.frame(still, dt=2.5) == "escape"  # back to acquire: clears the corpse
    assert "g" not in r.keys


def test_no_loot_after_fight_timeout() -> None:
    r = Rig(loot={"key": "g"}, fight_timeout_s=5)
    fighting = _fighting(r)
    r.frame(fighting)
    assert r.frame(fighting, dt=5) == "escape"
    assert r.frame(player(form="bear", target=None)) == "tab"
    assert "g" not in r.keys


# -- iteration 2: eat and drink ------------------------------------------------------


def test_drink_after_fight() -> None:
    r = Rig(rest={"drink_key": "8", "drink_below_mana": 40, "until_mana": 95})
    _to_after_fight(r)
    tired = player(form="bear", target=None, hp_pct=90.0, mana_pct=20.0)
    assert r.frame(tired) == "9"
    caster = replace(tired, form="caster")
    assert r.frame(caster) == "8"
    assert r.phase is Phase.REST
    assert r.frame(replace(caster, mana_pct=60.0), dt=5) is None
    assert r.frame(replace(caster, mana_pct=96.0), dt=5) == "tab"
    assert r.keys == ["9", "8", "tab"]


def test_heal_then_eat_and_drink() -> None:
    r = Rig(rest={"eat_key": "7", "drink_key": "8"})
    _to_after_fight(r)
    hurt = player(form="caster", target=None, hp_pct=30.0, mana_pct=30.0)
    assert [r.frame(hurt) for _ in range(2)] == ["q", "e"]
    assert r.frame(hurt, dt=2.1) == "7"
    assert r.frame(hurt) == "8"
    assert r.phase is Phase.REST
    assert r.frame(replace(hurt, hp_pct=96.0, mana_pct=50.0), dt=5) is None  # mana not back yet
    assert r.frame(replace(hurt, hp_pct=96.0, mana_pct=97.0), dt=5) == "tab"


def test_no_drink_when_mana_unknown() -> None:
    r = Rig(rest={"drink_key": "8"})
    _to_after_fight(r)
    assert r.frame(player(form="bear", target=None, hp_pct=90.0, mana_pct=None)) == "tab"


def test_attacked_while_resting() -> None:
    r = Rig(rest={"eat_key": "7"})
    _to_after_fight(r)
    hungry = player(form="caster", target=None, hp_pct=60.0)  # below 70: heal first
    assert [r.frame(hungry) for _ in range(2)] == ["q", "e"]
    assert r.frame(replace(hungry, hp_pct=45.0), dt=2.1) == "7"
    assert r.frame(replace(hungry, hp_pct=50.0, in_combat=True, target=MOB)) == "9"
    assert r.phase is Phase.BEAR


def test_rest_timeout() -> None:
    r = Rig(rest={"eat_key": "7", "timeout_s": 30})
    _to_after_fight(r)
    low = player(form="caster", target=None, hp_pct=40.0)
    r.frame(low)
    r.frame(low)
    assert r.frame(low, dt=2.1) == "7"
    assert r.frame(low, dt=20) is None
    assert r.frame(low, dt=11) == "tab"


# -- iteration 2: facing and range ---------------------------------------------------


def test_turn_default_side_when_mob_behind() -> None:
    r = Rig(movement={"turn_step_ms": 250, "default_turn": "left"})
    fighting = _fighting(r)  # baseline error seq 0
    behind = replace(fighting, ui_error="not_in_front", ui_error_seq=1)
    assert r.frame(behind, plates=[]) == "a"
    assert r.last.move and r.last.hold_ms == 250
    assert r.frame(behind, plates=[], dt=0.2) is None  # still turning; same error not again
    assert r.frame(behind, plates=[], dt=0.3) == "1"


def test_turn_toward_plate_side() -> None:
    r = Rig()
    fighting = _fighting(r)
    left = [Target(bbox=(10, 10, 20, 6), reaction="hostile")]
    right = [Target(bbox=(170, 10, 20, 6), reaction="hostile")]
    assert r.frame(replace(fighting, ui_error="not_in_front", ui_error_seq=1), plates=left) == "a"
    assert r.frame(replace(fighting, ui_error="not_in_front", ui_error_seq=2), plates=right) == "d"


def test_forward_on_out_of_range() -> None:
    r = Rig(movement={"forward_step_ms": 500})
    fighting = _fighting(r)
    far = replace(fighting, ui_error="out_of_range", ui_error_seq=1)
    assert r.frame(far) == "w"
    assert r.last.move and r.last.hold_ms == 500
    assert r.frame(far, dt=0.5) is None  # still walking
    assert r.frame(far, dt=0.2) == "1"


def test_old_error_ignored() -> None:
    r = Rig()
    r.frame(player(form="bear", target=MOB, ui_error="not_in_front", ui_error_seq=5))
    fighting = player(form="bear", target=MOB, in_combat=True, ui_error="not_in_front", ui_error_seq=5)
    assert [r.frame(fighting) for _ in range(3)] == ["1"] * 3


def test_other_errors_and_disabled_keys() -> None:
    r = Rig(movement={"forward": None})
    fighting = _fighting(r)
    assert r.frame(replace(fighting, ui_error="no_power", ui_error_seq=1)) == "1"
    assert r.frame(replace(fighting, ui_error="out_of_range", ui_error_seq=2)) == "1"


def test_input_holds_movement_for_its_duration() -> None:
    from wowbot.brain.policy import Action
    from wowbot.config import ControlConfig
    from wowbot.control.input import InputController

    class Ctl(InputController):
        def __init__(self) -> None:
            self.cfg = ControlConfig()
            self.held = []

        def hold(self, key, duration_ms, reason=""):
            self.held.append((key, duration_ms))
            return True

    c = Ctl()
    c.perform(Action("a", 250, "turn", move=True))
    c.perform(Action("1", 40, "maul"))
    (k1, d1), (k2, d2) = c.held
    assert k1 == "a" and 237 <= d1 <= 263
    assert k2 == "1" and d2 < 200
