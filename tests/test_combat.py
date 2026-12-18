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

    def frame(self, p: PlayerState | None, plates=PLATE, dt: float = GCD) -> str | None:
        """Advance the clock by ``dt`` and run one frame; returns the key sent, if any."""
        self.clock.now += dt
        action = self.brain.tick(GameState(timestamp=self.clock.now, targets=list(plates), player=p))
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
