"""Bridge strip decoding with synthetic strips rendered by numpy."""

from __future__ import annotations

import math
import time

import cv2
import numpy as np
import pytest

from wowbot.config import Settings, load_config
from wowbot.perception import bridge as br
from wowbot.perception.bridge import (
    BridgeReader,
    decode_strip,
    encode_body,
    hud_text,
    render_strip,
    selftest_payload,
)

ALL_AVAILABLE = 4095


def put(out: list[int], value: int, width: int) -> None:
    for k in reversed(range(width)):
        out.append((int(value) >> (6 * k)) & 63)


def header(
    client: int = 3,
    record_type: int = 1,
    counter: int = 1,
    mask: int = ALL_AVAILABLE,
    version: int = 1,
):
    out: list[int] = []
    put(out, version, 1)
    put(out, client, 1)
    put(out, record_type, 1)
    put(out, counter, 3)
    put(out, mask, 2)
    put(out, br.PAYLOAD_LENS[version], 2)
    return out


def state_payload(
    hp=87, power=40, power_type=0, level=12, pflags=0b01001, tflags=0b10101, reaction=2,
    t_hp=55, t_level=11, t_class=1, gcd=7, spell_count=3, cds=(0, 45, 1200), usable=0b101,
    map_x=0.4321, map_y=0.8765, zone=12, facing=math.pi / 2, ui_error=2, ui_seq=5, bags=17,
):
    out: list[int] = []
    put(out, hp, 2)
    put(out, power, 2)
    put(out, power_type, 1)
    put(out, level, 2)
    put(out, pflags, 1)
    put(out, tflags, 1)
    put(out, reaction, 1)
    put(out, t_hp, 2)
    put(out, t_level + 1 if t_level > 0 else (1 if t_level == -1 else 0), 2)
    put(out, t_class, 1)
    put(out, gcd, 2)
    put(out, spell_count, 1)
    padded = list(cds) + [0] * (8 - len(cds))
    for cd in padded:
        put(out, cd, 3)
    put(out, usable, 2)
    put(out, round(map_x * 262143), 3)
    put(out, round(map_y * 262143), 3)
    put(out, zone, 3)
    put(out, round(facing / (2 * math.pi) * 4095), 2)
    put(out, ui_error, 1)
    put(out, ui_seq, 1)
    put(out, bags, 2)
    assert len(out) == br.PAYLOAD_LEN
    return out


def strip(**kw) -> np.ndarray:
    head = {k: kw.pop(k) for k in ("client", "record_type", "counter", "mask") if k in kw}
    px = kw.pop("block_px", 4)
    offset = kw.pop("offset", (0, 0))
    return render_strip(encode_body(header(**head), state_payload(**kw)), px, offset=offset)


# -- decode_strip -------------------------------------------------------------------


def test_valid_strip_decodes_every_field() -> None:
    reading, loc = decode_strip(strip(), spell_names=["Fireball", "Frost Nova", "Blink"])
    assert reading.status == "ok" and reading.online
    p = reading.player
    assert p is not None and loc is not None and loc.pitch == 4
    assert (p.client, p.counter, p.hp_pct, p.level) == ("wotlk", 1, 87, 12)
    assert p.in_combat and not p.dead and not p.ghost and p.casting and not p.channeling
    assert (p.power_pct, p.power_type) == (40, "mana")
    assert p.target is not None and p.target.hostile and p.target.tapped_by_other
    assert not p.target.dead and not p.target.is_player
    assert (p.target.hp_pct, p.target.level, p.target.classification) == (55, 11, "elite")
    assert p.in_range is True and p.gcd_s == pytest.approx(0.7)
    assert [s.name for s in p.spells] == ["Fireball", "Frost Nova", "Blink"]
    assert [s.cooldown_s for s in p.spells] == [0.0, 4.5, 120.0]
    assert [s.usable for s in p.spells] == [True, False, True]
    assert p.map_x == pytest.approx(0.4321, abs=1e-5) and p.map_y == pytest.approx(0.8765, abs=1e-5)
    assert p.zone_id == 12 and p.facing == pytest.approx(math.pi / 2, abs=2e-3)
    assert (p.ui_error, p.ui_error_seq, p.free_bag_slots) == ("out_of_range", 5, 17)


def test_skull_level_and_no_target() -> None:
    p = decode_strip(strip(t_level=-1))[0].player
    assert p is not None and p.target is not None and p.target.level == -1
    p = decode_strip(strip(tflags=0))[0].player
    assert p is not None and p.target is None and p.target_available


def test_unavailable_fields_are_none_not_zero() -> None:
    mask = ALL_AVAILABLE & ~(br.AV_FACING | br.AV_SPELL_USABLE | br.AV_CASTING | br.AV_RANGE)
    p = decode_strip(strip(mask=mask, client=2))[0].player
    assert p is not None and p.client == "tbc"
    assert p.facing is None and p.casting is None and p.channeling is None
    assert p.in_range is None
    assert all(s.usable is None for s in p.spells)
    assert p.map_x is not None and p.hp_pct == 87


def test_wrong_checksum_is_rejected() -> None:
    blocks = encode_body(header(), state_payload())
    blocks[-1][0] = (blocks[-1][0] + 1) % 64
    reading, _ = decode_strip(render_strip(blocks))
    assert reading.status == "bad_checksum" and reading.player is None


def test_shifted_strip_is_found() -> None:
    reading, loc = decode_strip(strip(offset=(37, 21)))
    assert reading.status == "ok" and loc is not None and (loc.x0, loc.pitch) == (37, 4)


@pytest.mark.parametrize("shift", [-1, 1])
def test_colour_shift_of_one_still_decodes(shift: int) -> None:
    frame = strip().astype(np.int16) + shift
    frame = np.clip(frame, 0, 255).astype(np.uint8)
    assert decode_strip(frame)[0].status == "ok"


def test_gamma_noise_per_channel_still_decodes() -> None:
    rng = np.random.default_rng(1)
    frame = strip().astype(np.int16) + rng.integers(-1, 2, size=(200, 400, 4))
    assert decode_strip(np.clip(frame, 0, 255).astype(np.uint8))[0].status == "ok"


def test_scaled_strip_with_non_integer_pitch() -> None:
    frame = strip(block_px=8)
    small = cv2.resize(frame, None, fx=0.7, fy=0.7, interpolation=cv2.INTER_NEAREST)
    reading, loc = decode_strip(small)
    assert reading.status == "ok" and loc is not None and 5 <= loc.pitch <= 6


def test_colour_shift_of_three_is_caught_not_misread() -> None:
    frame = np.clip(strip().astype(np.int16) + 3, 0, 255).astype(np.uint8)
    reading = decode_strip(frame)[0]
    assert reading.player is None or reading.player.hp_pct == 87


def test_bgr_three_channel_frame() -> None:
    frame = strip()[..., :3].copy()
    assert decode_strip(frame)[0].status == "ok"


def test_missing_strip() -> None:
    frame = np.full((200, 400, 4), 40, dtype=np.uint8)
    reading, loc = decode_strip(frame)
    assert reading.status == "missing" and reading.player is None and loc is None


def test_error_strip() -> None:
    blocks = [list(br.MAGIC0), list(br.MAGIC1_ERROR), [2, 1, 0]] + [[0, 0, 0]] * 23
    reading, _ = decode_strip(render_strip(blocks))
    assert reading.status == "addon_error" and "wrong client" in reading.detail


def test_selftest_pattern() -> None:
    blocks = encode_body(header(record_type=62, mask=0), selftest_payload())
    assert decode_strip(render_strip(blocks))[0].status == "selftest_ok"
    bad = selftest_payload()
    bad[10] = (bad[10] + 1) % 64
    reading = decode_strip(render_strip(encode_body(header(record_type=62, mask=0), bad)))[0]
    assert reading.status == "selftest_bad" and not reading.online


def test_bad_header_version() -> None:
    head = header()
    head[0] = 3  # 1 and 2 are known record versions
    assert decode_strip(render_strip(encode_body(head, state_payload())))[0].status == "bad_header"


# -- BridgeReader -----------------------------------------------------------------------


def test_reader_online_then_offline_after_bad_frames() -> None:
    reader = BridgeReader(client="wotlk", offline_after_frames=3)
    assert reader.read(strip(counter=1), 0.0).player is not None and reader.online
    blank = np.full((200, 400, 4), 40, dtype=np.uint8)
    for i in range(2):
        r = reader.read(blank, 0.1 * (i + 1))
        assert r.player is None and r.online  # not offline yet, but no stale values
    r = reader.read(blank, 0.3)
    assert not r.online and "OFFLINE" in hud_text(r)


def test_reader_refuses_other_client() -> None:
    reader = BridgeReader(client="vanilla")
    r = reader.read(strip(client=3), 0.0)
    assert r.status == "wrong_client" and r.player is None and not r.online


def test_reader_stale_counter() -> None:
    reader = BridgeReader(client="wotlk", stale_s=1.0)
    assert reader.read(strip(counter=7), 0.0).status == "ok"
    assert reader.read(strip(counter=7), 0.9).status == "ok"
    r = reader.read(strip(counter=7), 1.5)
    assert r.status == "stale" and r.player is None and not r.online
    assert reader.read(strip(counter=8), 1.6).online


def test_reader_finds_moved_strip() -> None:
    reader = BridgeReader(client="wotlk")
    assert reader.read(strip(counter=1), 0.0).status == "ok"
    assert reader.read(strip(counter=2, offset=(50, 30)), 0.1).status == "ok"


def test_decode_cost_under_one_ms() -> None:
    reader = BridgeReader(client="wotlk")
    frame = np.full((1440, 3440, 4), 40, dtype=np.uint8)
    frame[:200, :400] = strip()
    reader.read(frame, 0.0)  # locate once
    n = 200
    start = time.perf_counter()
    for i in range(n):
        reader.read(frame, 0.001 * i)
    per_frame_ms = (time.perf_counter() - start) / n * 1000
    assert per_frame_ms < 1.0, per_frame_ms


def test_hud_text() -> None:
    r = decode_strip(strip())[0]
    text = hud_text(r)
    assert "bridge wotlk" in text and "hp 87%" in text and "COMBAT" in text
    assert hud_text(None) == "bridge: disabled"


# -- config -------------------------------------------------------------------------


def test_bridge_config_defaults_and_yaml(tmp_path) -> None:
    s = Settings()
    assert s.bridge.enabled is False and s.wow.client == "wotlk"
    path = tmp_path / "s.yaml"
    path.write_text(
        "wow:\n  client: vanilla\nbridge:\n  enabled: true\n  spells: [Fireball]\n"
        "  range_action_slot: 2\n",
        encoding="utf-8",
    )
    s = load_config(path)
    assert s.wow.client == "vanilla" and s.bridge.spells == ["Fireball"]
    assert s.bridge.range_action_slot == 2


def test_bridge_config_rejects_bad_values(tmp_path) -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Settings.model_validate({"wow": {"client": "cata"}})
    with pytest.raises(ValidationError):
        Settings.model_validate({"bridge": {"spells": [str(i) for i in range(9)]}})


def test_shipped_settings_load() -> None:
    s = load_config("configs/settings.yaml")
    assert s.bridge.enabled is False and s.wow.client in ("vanilla", "tbc", "wotlk")


# -- record v2 (modern client) ------------------------------------------------------------


def strip_v2(
    vitals=(87.0, 40.0, 40.0, 55.0),
    form: int = 0,
    power_type: int = 0,
    mask: int = ALL_AVAILABLE,
    tflags: int = 0b10101,
    vitals_px=None,
    **kw,
) -> np.ndarray:
    payload = state_payload(hp=0, power=0, t_hp=0, power_type=power_type, tflags=tflags, **kw)
    put(payload, form, 1)
    put(payload, 0, 2)
    head = header(client=4, mask=mask, version=2)
    px = vitals_px or [br.vital_pixel(v, i) for i, v in enumerate(vitals)]
    return render_strip(encode_body(head, payload), vitals=px)


def test_v2_decodes_vitals_and_record() -> None:
    reading, _ = decode_strip(strip_v2(), spell_names=["Fireball", "Frost Nova", "Blink"])
    assert reading.status == "ok", reading.detail
    p = reading.player
    assert p.client == "modern" and p.form == "caster" and p.power_type == "mana"
    assert p.hp_pct == pytest.approx(87, abs=0.4)
    assert p.mana_pct == pytest.approx(40, abs=0.4)
    assert p.power_pct == pytest.approx(40, abs=0.4)
    assert p.target is not None and p.target.hp_pct == pytest.approx(55, abs=0.4)
    assert p.level == 12 and p.zone_id == 12 and p.free_bag_slots == 17
    assert [s.cooldown_s for s in p.spells] == [0.0, 4.5, 120.0]


@pytest.mark.parametrize(
    ("form", "power_type", "name", "ptype"),
    [(1, 3, "cat", "energy"), (5, 1, "bear", "rage"), (31, 8, "moonkin", "lunar_power")],
)
def test_v2_druid_forms(form: int, power_type: int, name: str, ptype: str) -> None:
    p = decode_strip(strip_v2(vitals=(100.0, 62.0, 75.0, 10.0), form=form,
                              power_type=power_type))[0].player
    assert (p.form, p.power_type) == (name, ptype)
    assert p.power_pct == pytest.approx(75, abs=0.4)
    assert p.mana_pct == pytest.approx(62, abs=0.4)
    assert p.hp_pct == 100.0


def test_v2_form_codes() -> None:
    assert decode_strip(strip_v2(form=62))[0].player.form == "other"
    assert decode_strip(strip_v2(form=63))[0].player.form is None
    assert decode_strip(strip_v2(form=40))[0].player.form == "other"


def test_v2_no_target_paints_black() -> None:
    p = decode_strip(strip_v2(vitals=(87.0, 40.0, 40.0, None), tflags=0))[0].player
    assert p.target is None and p.target_available


@pytest.mark.parametrize("slot", range(4))
def test_v2_damaged_vitals_block_is_unset(slot: int) -> None:
    px = [br.vital_pixel(v, i) for i, v in enumerate((87.0, 40.0, 40.0, 55.0))]
    px[slot] = [200, 200, br.VITAL_MARKERS[slot]]  # complement broken
    p = decode_strip(strip_v2(vitals_px=px))[0].player
    values = [p.hp_pct, p.mana_pct, p.power_pct, p.target.hp_pct]
    assert values[slot] is None
    assert all(v is not None for i, v in enumerate(values) if i != slot)


def test_v2_wrong_marker_is_unset() -> None:
    px = [br.vital_pixel(v, i) for i, v in enumerate((87.0, 40.0, 40.0, 55.0))]
    px[0] = br.vital_pixel(87.0, 1)  # slot 1's marker in slot 0
    assert decode_strip(strip_v2(vitals_px=px))[0].player.hp_pct is None


@pytest.mark.parametrize("shift", [-2, 2])
def test_v2_colour_shift_of_two_still_decodes(shift: int) -> None:
    # Vitals only: the record's sextets tolerate +-1 (checksum), the vitals +-2.
    frame = strip_v2()
    vit = frame[:4, 27 * 4 :, :3].astype(np.int16) + shift
    frame[:4, 27 * 4 :, :3] = np.clip(vit, 0, 255)
    p = decode_strip(frame)[0].player
    assert p.hp_pct == pytest.approx(87, abs=1.0)
    assert p.target.hp_pct == pytest.approx(55, abs=1.0)


def test_v2_colour_shift_of_five_is_caught_not_misread() -> None:
    frame = strip_v2()
    frame[:4, 27 * 4 :, :3] = np.clip(frame[:4, 27 * 4 :, :3].astype(np.int16) + 5, 0, 255)
    p = decode_strip(frame)[0].player
    assert (p.hp_pct, p.mana_pct, p.power_pct, p.target.hp_pct) == (None, None, None, None)


def test_v2_vitals_full_range() -> None:
    for value in (0.0, 0.4, 33.3, 99.6, 100.0):
        p = decode_strip(strip_v2(vitals=(value, value, value, value)))[0].player
        assert p.hp_pct == pytest.approx(value, abs=0.25)


def test_v2_strip_cut_off_by_frame_edge() -> None:
    frame = strip_v2()[:, : 29 * 4]  # record fits, vitals do not
    assert decode_strip(frame)[0].status == "missing"


def test_v2_selftest() -> None:
    head = header(client=4, record_type=62, mask=0, version=2)
    body = encode_body(head, selftest_payload(br.PAYLOAD_LEN_V2))
    good = [br.vital_pixel(v, i) for i, v in enumerate(br.VITALS_SELFTEST)]
    assert decode_strip(render_strip(body, vitals=good))[0].status == "selftest_ok"
    bad = list(good)
    bad[2] = br.vital_pixel(50.0, 2)
    assert decode_strip(render_strip(body, vitals=bad))[0].status == "selftest_bad"


def test_v2_reader_and_hud() -> None:
    reader = BridgeReader(client="modern")
    reading = reader.read(strip_v2(form=1, power_type=3, vitals=(87.0, 40.0, 75.0, 55.0)), 0.0)
    assert reading.status == "ok" and reading.online
    text = hud_text(reading)
    assert "hp 87.1%" in text and "cat" in text and "mana 40" in text and "energy 74.9%" in text
    other = BridgeReader(client="wotlk").read(strip_v2(), 0.0)
    assert other.status == "wrong_client"


def test_v1_strip_still_decodes_next_to_v2_code() -> None:
    p = decode_strip(strip())[0].player
    assert p.hp_pct == 87 and p.mana_pct == 40 and p.form is None
    assert decode_strip(strip(power_type=3))[0].player.mana_pct is None


def test_v2_decode_cost_under_one_ms() -> None:
    reader = BridgeReader(client="modern")
    frame = np.full((1440, 3440, 4), 40, dtype=np.uint8)
    frame[:200, :400] = strip_v2()
    reader.read(frame, 0.0)
    n = 200
    start = time.perf_counter()
    for i in range(n):
        reader.read(frame, 0.001 * i)
    assert (time.perf_counter() - start) / n * 1000 < 1.0
