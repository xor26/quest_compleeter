"""Decode the QuestCompleeterBridge addon strip into a typed player state.

The format is specified in ``addon/README.md``. In short: a row of square
blocks at the top-left of the screen; each block's R, G, B carry three 6-bit
sextets; blocks 0-1 are magic, then a 10-sextet header, a 59-sextet payload
and a per-channel checksum block. Record v2 (the modern 12.x client) has a
62-sextet payload and is followed by four curve-painted vitals blocks whose
channels are 8-bit values, not sextets.

``decode_strip`` is a pure function of one frame. ``BridgeReader`` adds what
needs memory across frames: the cached strip position, the offline counter
and the frozen-counter (stale) check. A frame that does not decode yields no
player state, never the last good one.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

log = logging.getLogger(__name__)

RECORD_VERSION = 1
HEADER_LEN = 10
PAYLOAD_LEN = 59
BODY_BLOCKS = (HEADER_LEN + PAYLOAD_LEN) // 3  # 23
BLOCKS = 2 + BODY_BLOCKS + 1  # 26
MAX_SPELLS = 8

# Record v2 (modern client): longer payload, then the vitals blocks.
RECORD_VERSION_V2 = 2
PAYLOAD_LEN_V2 = 62
BODY_BLOCKS_V2 = (HEADER_LEN + PAYLOAD_LEN_V2) // 3  # 24
RECORD_BLOCKS_V2 = 2 + BODY_BLOCKS_V2 + 1  # 27
VITALS = 4  # player HP, player mana, player current power, target HP
BLOCKS_V2 = RECORD_BLOCKS_V2 + VITALS  # 31
VITAL_MARKERS = (48, 112, 176, 240)  # B channel of slots 0..3
VITAL_TOL = 4  # |R + G - 255| and |B - marker| limits, 8-bit units
VITALS_SELFTEST = (0.0, 20.0, 60.0, 100.0)
PAYLOAD_LENS = {RECORD_VERSION: PAYLOAD_LEN, RECORD_VERSION_V2: PAYLOAD_LEN_V2}

CLIENT_IDS = {1: "vanilla", 2: "tbc", 3: "wotlk", 4: "modern"}
CLIENT_NUMBERS = {name: number for number, name in CLIENT_IDS.items()}
RECORD_STATE = 1
RECORD_SELFTEST = 62

MAGIC0 = (63, 0, 63)
MAGIC1 = (0, 63, 0)
MAGIC1_ERROR = (63, 63, 0)

# Availability mask bits.
AV_POWER, AV_CASTING, AV_TARGET, AV_GCD = 1, 2, 4, 8
AV_SPELL_CD, AV_SPELL_USABLE, AV_RANGE, AV_POSITION = 16, 32, 64, 128
AV_ZONE, AV_FACING, AV_UI_ERROR, AV_BAGS = 256, 512, 1024, 2048

ADDON_ERRORS = {1: "lua error", 2: "wrong client", 3: "no config"}
UI_ERRORS = {
    1: "not_in_front",
    2: "out_of_range",
    3: "line_of_sight",
    4: "no_power",
    5: "moving",
    6: "inventory_full",
    7: "not_ready",
    8: "invalid_target",
    9: "no_target",
    10: "target_dead",
    63: "other",
}
CLASSIFICATIONS = ("normal", "elite", "rareelite", "worldboss", "rare", "trivial")
POWER_TYPES = {0: "mana", 1: "rage", 2: "focus", 3: "energy", 6: "runic_power", 8: "lunar_power"}
# GetShapeshiftFormID values (record v2); 0 = no form, 62 = another id.
FORMS = {
    0: "caster",
    1: "cat",
    3: "travel",
    4: "aquatic",
    5: "bear",
    8: "bear",  # Dire Bear Form on clients that keep the old id
    27: "flight",
    29: "flight",
    31: "moonkin",
    36: "treant",
}

# A pixel matches a magic colour when every channel is within this many
# 8-bit units; finding the strip needs much less precision than decoding it
# (which is exact up to +-1 per channel, see addon/README.md).
_MATCH_TOL = 24


# -- types --------------------------------------------------------------------


@dataclass(slots=True, frozen=True)
class TargetState:
    dead: bool
    tapped_by_other: bool
    is_player: bool
    reaction: int | None  # UnitReaction 1..8 (1-3 hostile, 4 neutral, 5-8 friendly)
    hp_pct: float | None  # int on v1; float on modern, None if its vitals block is damaged
    level: int | None  # None = unknown, -1 = "??" (skull)
    classification: str

    @property
    def hostile(self) -> bool:
        return self.reaction is not None and self.reaction <= 3


@dataclass(slots=True, frozen=True)
class SpellState:
    name: str | None  # from bridge.spells, when the bot knows the list
    cooldown_s: float | None
    usable: bool | None


@dataclass(slots=True, frozen=True)
class PlayerState:
    """One decoded record. ``None`` fields are unavailable on this client."""

    client: str
    counter: int
    hp_pct: float | None  # int on v1; float on modern, None if its vitals block is damaged
    level: int
    in_combat: bool
    dead: bool
    ghost: bool
    power_pct: int | None
    power_type: str | None
    casting: bool | None
    channeling: bool | None
    target: TargetState | None  # None = no target (or unavailable)
    target_available: bool
    in_range: bool | None
    gcd_s: float | None
    spells: tuple[SpellState, ...]
    map_x: float | None
    map_y: float | None
    zone_id: int | None  # 0 = zone not in the addon's table
    facing: float | None  # radians, 0..2*pi
    ui_error: str | None  # last UI error since login, None = none yet
    ui_error_seq: int
    free_bag_slots: int | None
    # Mana even while another power is shown (druid forms); v1: when power is mana.
    mana_pct: float | None = None
    form: str | None = None  # record v2 only: caster, cat, bear, ... or other


@dataclass(slots=True)
class BridgeReading:
    """What the bridge said on one frame.

    status: ``ok`` | ``selftest_ok`` | ``selftest_bad`` | ``missing`` |
    ``bad_checksum`` | ``bad_header`` | ``addon_error`` | ``wrong_client`` |
    ``stale`` | ``disabled``.
    """

    status: str
    player: PlayerState | None = None
    detail: str = ""
    online: bool = False


@dataclass(slots=True, frozen=True)
class StripLocation:
    x0: float  # left edge of block 0, frame px
    y: float  # vertical centre of the strip, frame px
    pitch: float  # block width, frame px


# -- sextet coding ---------------------------------------------------------------


def sextet_to_byte(s: int) -> int:
    return round(s * 255 / 63)


def byte_to_sextet(c: np.ndarray | int) -> np.ndarray:
    return np.clip(np.rint(np.asarray(c, dtype=np.float64) * 63 / 255), 0, 63).astype(np.int64)


def checksum(sextets: list[int] | np.ndarray) -> tuple[int, int, int]:
    s = np.asarray(sextets, dtype=np.int64)
    return tuple(int(s[k::3].sum() % 64) for k in range(3))  # type: ignore[return-value]


def selftest_payload(length: int = PAYLOAD_LEN) -> list[int]:
    return [(7 * j + 5) % 64 for j in range(length)]


def decode_vital(rgb, slot: int) -> float | None:
    """A vitals block's value in percent, or None if it fails its checks."""
    r, g, b = (int(v) for v in rgb)
    if abs(r + g - 255) > VITAL_TOL or abs(b - VITAL_MARKERS[slot]) > VITAL_TOL:
        return None
    value = (r + 255 - g) / 2.0 / 255.0 * 100.0
    return round(min(100.0, max(0.0, value)), 1)


def vital_pixel(value: float | None, slot: int) -> list[int]:
    """The RGB bytes the addon paints for ``value`` percent (None = black)."""
    if value is None:
        return [0, 0, 0]
    r = round(value / 100.0 * 255)
    return [r, 255 - r, VITAL_MARKERS[slot]]


class _Cursor:
    def __init__(self, sextets: np.ndarray) -> None:
        self.s = sextets
        self.i = 0

    def take(self, width: int) -> int:
        value = 0
        for k in range(width):
            value = value * 64 + int(self.s[self.i + k])
        self.i += width
        return value


# -- locating and sampling ---------------------------------------------------------


def _rgb(frame: np.ndarray) -> np.ndarray:
    """View a BGR(A) frame as RGB channels (no copy of pixel data)."""
    return frame[..., 2::-1] if frame.shape[-1] >= 3 else frame


def _matches(rgb: np.ndarray, sextets: tuple[int, int, int]) -> np.ndarray:
    target = np.array([sextet_to_byte(s) for s in sextets], dtype=np.int16)
    return (np.abs(rgb.astype(np.int16) - target) <= _MATCH_TOL).all(axis=-1)


def _run(mask_row: np.ndarray, start: int) -> int:
    n = 0
    while start + n < mask_row.shape[0] and mask_row[start + n]:
        n += 1
    return n


def locate_strip(frame: np.ndarray, search: tuple[int, int] = (400, 120)) -> StripLocation | None:
    """Find the strip's magic blocks in the top-left ``search`` (w, h) area."""
    w, h = search
    rgb = _rgb(frame[:h, :w])
    m0 = _matches(rgb, MAGIC0)
    if not m0.any():
        return None
    m1 = _matches(rgb, MAGIC1) | _matches(rgb, MAGIC1_ERROR)
    ys, xs = np.nonzero(m0)
    # Candidates in raster order; the first that is followed by block 1 wins.
    tried = 0
    for y, x in zip(ys, xs, strict=True):
        if x > 0 and m0[y, x - 1]:
            continue  # not the left edge of a run
        run0 = _run(m0[y], x)
        run1 = _run(m1[y], x + run0)
        if run0 >= 1 and run1 >= 1 and abs(run0 - run1) <= max(1, run0 // 4):
            pitch = (run0 + run1) / 2.0
            column = m0[:, x + run0 // 2]
            height = _run(column, y)
            return StripLocation(x0=float(x), y=y + height / 2.0, pitch=pitch)
        tried += 1
        if tried > 64:
            break
    return None


def sample_pixels(
    frame: np.ndarray, loc: StripLocation, count: int = BLOCKS_V2
) -> np.ndarray | None:
    """RGB bytes at the centres of up to ``count`` blocks, shape (n, 3).

    Fewer than ``count`` are returned when the frame ends first (a v1 strip
    needs only 26); None if not even a v1 strip fits.
    """
    xs = np.floor(loc.x0 + (np.arange(count) + 0.5) * loc.pitch).astype(np.int64)
    xs = xs[xs < frame.shape[1]]
    y = math.floor(loc.y)
    if y < 0 or y >= frame.shape[0] or len(xs) < BLOCKS:
        return None
    return _rgb(frame[y, xs]).astype(np.int64)


def sample_blocks(frame: np.ndarray, loc: StripLocation, count: int = BLOCKS) -> np.ndarray | None:
    """Sextets of ``count`` blocks, shape (count, 3), or None if off-frame."""
    pixels = sample_pixels(frame, loc, count)
    if pixels is None or len(pixels) < count:
        return None
    return byte_to_sextet(pixels)


# -- decoding ----------------------------------------------------------------------


def decode_pixels(
    pixels: np.ndarray, spell_names: list[str] | None = None
) -> BridgeReading:
    """Decode sampled block colours (RGB bytes, shape (n, 3)) into a reading."""
    blocks = byte_to_sextet(pixels)
    if tuple(blocks[0]) != MAGIC0:
        return BridgeReading("missing", detail="no magic")
    if tuple(blocks[1]) == MAGIC1_ERROR:
        code = int(blocks[2][0])
        client = CLIENT_IDS.get(int(blocks[2][1]), "?")
        reason = ADDON_ERRORS.get(code, f"code {code}")
        return BridgeReading("addon_error", detail=f"{reason} ({client})")
    if tuple(blocks[1]) != MAGIC1:
        return BridgeReading("missing", detail="no magic")

    v2 = int(blocks[2][0]) == RECORD_VERSION_V2
    body_blocks = BODY_BLOCKS_V2 if v2 else BODY_BLOCKS
    if v2 and len(blocks) < BLOCKS_V2:
        return BridgeReading("missing", detail="strip off frame")
    body = blocks[2 : 2 + body_blocks].reshape(-1)
    if tuple(int(v) for v in blocks[2 + body_blocks]) != checksum(body):
        return BridgeReading("bad_checksum")
    vitals = None
    if v2:
        first = RECORD_BLOCKS_V2
        vitals = [decode_vital(pixels[first + i], i) for i in range(VITALS)]

    cur = _Cursor(body)
    version = cur.take(1)
    client_no = cur.take(1)
    record_type = cur.take(1)
    counter = cur.take(3)
    mask = cur.take(2)
    length = cur.take(2)
    client = CLIENT_IDS.get(client_no)
    if PAYLOAD_LENS.get(version) != length or client is None:
        return BridgeReading(
            "bad_header", detail=f"version={version} client={client_no} length={length}"
        )

    if record_type == RECORD_SELFTEST:
        payload = [int(v) for v in body[HEADER_LEN:]]
        ok = payload == selftest_payload(length)
        if vitals is not None:
            ok = ok and all(
                v is not None and abs(v - want) <= 1.0
                for v, want in zip(vitals, VITALS_SELFTEST, strict=True)
            )
        return BridgeReading(
            "selftest_ok" if ok else "selftest_bad", detail=client, online=ok
        )
    if record_type != RECORD_STATE:
        return BridgeReading("bad_header", detail=f"record type {record_type}")

    return BridgeReading(
        "ok",
        player=_decode_state(cur, client, counter, mask, spell_names, vitals),
        online=True,
    )


def _decode_state(
    cur: _Cursor,
    client: str,
    counter: int,
    mask: int,
    spell_names: list[str] | None,
    vitals: list[float | None] | None = None,
) -> PlayerState:
    """``vitals`` (record v2): HP, mana, current power, target HP in percent."""
    def has(bit: int) -> bool:
        return bool(mask & bit)

    hp = cur.take(2)
    power = cur.take(2)
    power_type = cur.take(1)
    level = cur.take(2)
    pflags = cur.take(1)
    tflags = cur.take(1)
    reaction = cur.take(1)
    t_hp = cur.take(2)
    t_level = cur.take(2)
    t_class = cur.take(1)
    gcd = cur.take(2)
    spell_count = cur.take(1)
    cds = [cur.take(3) for _ in range(MAX_SPELLS)]
    usable_bits = cur.take(2)
    map_x = cur.take(3)
    map_y = cur.take(3)
    zone = cur.take(3)
    facing = cur.take(2)
    ui_error = cur.take(1)
    ui_seq = cur.take(1)
    bags = cur.take(2)
    form: str | None = None
    hp_value: float | None = hp
    power_value: float | None = power
    t_hp_value: float | None = t_hp
    mana_value: float | None = power if has(AV_POWER) and power_type == 0 else None
    if vitals is not None:
        form_code = cur.take(1)
        cur.take(2)  # reserved
        form = None if form_code == 63 else FORMS.get(form_code, "other")
        hp_value, mana_value, power_value, t_hp_value = vitals

    target = None
    if has(AV_TARGET) and tflags & 1:
        target = TargetState(
            dead=bool(tflags & 2),
            tapped_by_other=bool(tflags & 4),
            is_player=bool(tflags & 8),
            reaction=reaction or None,
            hp_pct=t_hp_value,
            level=None if t_level == 0 else (-1 if t_level == 1 else t_level - 1),
            classification=CLASSIFICATIONS[t_class] if t_class < len(CLASSIFICATIONS) else "normal",
        )
    names = list(spell_names or [])
    spells = tuple(
        SpellState(
            name=names[i] if i < len(names) else None,
            cooldown_s=cds[i] / 10.0 if has(AV_SPELL_CD) else None,
            usable=bool(usable_bits & (1 << i)) if has(AV_SPELL_USABLE) else None,
        )
        for i in range(min(spell_count, MAX_SPELLS))
    )
    return PlayerState(
        client=client,
        counter=counter,
        hp_pct=hp_value,
        level=level,
        in_combat=bool(pflags & 1),
        dead=bool(pflags & 2),
        ghost=bool(pflags & 4),
        power_pct=power_value if has(AV_POWER) else None,
        power_type=POWER_TYPES.get(power_type, str(power_type)) if has(AV_POWER) else None,
        casting=bool(pflags & 8) if has(AV_CASTING) else None,
        channeling=bool(pflags & 16) if has(AV_CASTING) else None,
        target=target,
        target_available=has(AV_TARGET),
        in_range=bool(tflags & 16) if has(AV_RANGE) else None,
        gcd_s=gcd / 10.0 if has(AV_GCD) else None,
        spells=spells,
        map_x=map_x / 262143.0 if has(AV_POSITION) else None,
        map_y=map_y / 262143.0 if has(AV_POSITION) else None,
        zone_id=zone if has(AV_ZONE) else None,
        facing=facing / 4095.0 * 2 * math.pi if has(AV_FACING) else None,
        ui_error=(UI_ERRORS.get(ui_error, "other") if ui_error else None)
        if has(AV_UI_ERROR)
        else None,
        ui_error_seq=ui_seq,
        free_bag_slots=bags if has(AV_BAGS) else None,
        mana_pct=mana_value,
        form=form,
    )


def _refine(
    frame: np.ndarray, est: StripLocation, spell_names: list[str] | None
) -> tuple[BridgeReading, StripLocation]:
    """Try block pitches near the measured one until a record decodes.

    The pitch measured from blocks 0-1 is only accurate to about a pixel when
    the strip is scaled, and the error grows along the strip; the checksum
    picks the pitch that is right for all the record's blocks.
    """
    candidates = sorted(
        (est.pitch + d / 20.0 for d in range(-20, 21)), key=lambda p: abs(p - est.pitch)
    )
    first: tuple[BridgeReading, StripLocation] | None = None
    for pitch in candidates:
        if pitch < 1.0:
            continue
        loc = StripLocation(est.x0, est.y, pitch)
        pixels = sample_pixels(frame, loc)
        if pixels is None:
            continue
        reading = decode_pixels(pixels, spell_names)
        if reading.status not in ("bad_checksum", "missing"):
            return reading, loc
        if first is None:
            first = (reading, loc)
    if first is None:
        return BridgeReading("missing", detail="strip off frame"), est
    return first


def decode_strip(
    frame: np.ndarray,
    search: tuple[int, int] = (400, 120),
    spell_names: list[str] | None = None,
    location: StripLocation | None = None,
) -> tuple[BridgeReading, StripLocation | None]:
    """Decode the strip at ``location``, or locate it first when not given."""
    if location is not None:
        pixels = sample_pixels(frame, location)
        if pixels is None:
            return BridgeReading("missing", detail="strip off frame"), None
        return decode_pixels(pixels, spell_names), location
    est = locate_strip(frame, search)
    if est is None:
        return BridgeReading("missing", detail="strip not found"), None
    return _refine(frame, est, spell_names)


# -- rendering (tests, self-checks) -------------------------------------------------


def encode_body(header: list[int], payload: list[int]) -> list[list[int]]:
    """Blocks (as sextet triples) for a record: magic, body, checksum."""
    body = header + payload
    if len(header) != HEADER_LEN or len(payload) not in PAYLOAD_LENS.values():
        raise ValueError(f"bad body: header {len(header)}, payload {len(payload)} sextets")
    blocks = [list(MAGIC0), list(MAGIC1)]
    blocks += [body[i : i + 3] for i in range(0, len(body), 3)]
    blocks.append(list(checksum(body)))
    return blocks


def render_strip(
    blocks: list[list[int]],
    block_px: int = 4,
    frame_size: tuple[int, int] = (200, 400),
    offset: tuple[int, int] = (0, 0),
    channels: int = 4,
    vitals: list[list[int]] | None = None,
) -> np.ndarray:
    """Paint sextet blocks, then optional raw RGB ``vitals``, into a frame."""
    pixels = [[sextet_to_byte(s) for s in block] for block in blocks]
    return render_pixels(pixels + list(vitals or []), block_px, frame_size, offset, channels)


def render_pixels(
    pixels: list[list[int]],
    block_px: int = 4,
    frame_size: tuple[int, int] = (200, 400),
    offset: tuple[int, int] = (0, 0),
    channels: int = 4,
) -> np.ndarray:
    """Paint blocks of RGB bytes into a BGR(A) frame of ``frame_size`` (h, w)."""
    h, w = frame_size
    frame = np.full((h, w, channels), 40, dtype=np.uint8)
    ox, oy = offset
    for i, (r, g, b) in enumerate(pixels):
        x = ox + i * block_px
        frame[oy : oy + block_px, x : x + block_px, 0] = b
        frame[oy : oy + block_px, x : x + block_px, 1] = g
        frame[oy : oy + block_px, x : x + block_px, 2] = r
        if channels == 4:
            frame[oy : oy + block_px, x : x + block_px, 3] = 255
    return frame


# -- stateful reader ------------------------------------------------------------------


@dataclass
class BridgeReader:
    """Per-frame bridge decoding with liveness tracking.

    The bridge is ``online`` after a valid record and goes offline after
    ``offline_after_frames`` consecutive bad frames, or when the frame counter
    has not changed for ``stale_s`` seconds while new frames keep arriving.
    A record from a different client than ``client`` is refused.
    """

    client: str
    search: tuple[int, int] = (400, 120)
    spell_names: list[str] = field(default_factory=list)
    offline_after_frames: int = 5
    stale_s: float = 1.0
    clock: Callable[[], float] | None = None

    _location: StripLocation | None = field(default=None, init=False)
    _bad_frames: int = field(default=0, init=False)
    _last_counter: int | None = field(default=None, init=False)
    _counter_since: float = field(default=0.0, init=False)
    online: bool = field(default=False, init=False)
    last_status: str = field(default="missing", init=False)

    @classmethod
    def from_config(cls, bridge_cfg, client: str) -> BridgeReader:
        return cls(
            client=client,
            search=tuple(bridge_cfg.search),
            spell_names=list(bridge_cfg.spells),
            offline_after_frames=bridge_cfg.offline_after_frames,
            stale_s=bridge_cfg.stale_s,
        )

    def read(self, frame: np.ndarray, ts: float) -> BridgeReading:
        reading, loc = decode_strip(frame, self.search, self.spell_names, self._location)
        if reading.status in ("missing", "bad_checksum") and self._location is not None:
            # The strip may have moved (UI scale, resolution): search again once.
            reading, loc = decode_strip(frame, self.search, self.spell_names)
        self._location = loc if reading.status not in ("missing",) else None

        if reading.player is not None and reading.player.client != self.client:
            reading = BridgeReading(
                "wrong_client",
                detail=f"strip from {reading.player.client}, configured {self.client}",
            )
            if self.last_status != "wrong_client":
                log.error("bridge: %s", reading.detail)

        if reading.status == "ok" and reading.player is not None:
            counter = reading.player.counter
            if counter != self._last_counter:
                self._last_counter = counter
                self._counter_since = ts
            elif ts - self._counter_since > self.stale_s:
                reading = BridgeReading("stale", detail=f"counter frozen at {counter}")

        if reading.online and reading.status in ("ok", "selftest_ok"):
            self._bad_frames = 0
            self.online = True
        else:
            reading.player = None
            self._bad_frames += 1
            if self._bad_frames >= self.offline_after_frames or reading.status in (
                "wrong_client",
                "addon_error",
                "stale",
            ):
                if self.online:
                    log.warning("bridge offline: %s %s", reading.status, reading.detail)
                self.online = False
        reading.online = self.online
        self.last_status = reading.status
        return reading


def hud_text(reading: BridgeReading | None) -> str:
    """One HUD line describing the bridge state."""
    if reading is None:
        return "bridge: disabled"
    p = reading.player
    if p is None:
        status = reading.status.upper().replace("_", " ")
        extra = f" ({reading.detail})" if reading.detail else ""
        prefix = "BRIDGE OFFLINE" if not reading.online else "bridge"
        return f"{prefix}: {status}{extra}"
    parts = [f"bridge {p.client}", f"hp {_pct(p.hp_pct)}"]
    if p.form is not None:
        parts.append(p.form)
    if p.mana_pct is not None and p.power_type != "mana":
        parts.append(f"mana {_pct(p.mana_pct)}")
    if p.power_type is not None:
        parts.append(f"{p.power_type} {_pct(p.power_pct)}")
    if p.target is not None:
        parts.append(f"tgt {_pct(p.target.hp_pct)}" + (" dead" if p.target.dead else ""))
    if p.map_x is not None and p.map_y is not None:
        parts.append(f"xy {p.map_x * 100:.1f},{p.map_y * 100:.1f} z{p.zone_id}")
    if p.in_combat:
        parts.append("COMBAT")
    return "  ".join(parts)


def _pct(value: float | None) -> str:
    if value is None:
        return "?"
    return f"{value:g}%"
