import numpy as np

from wowbot.perception.types import Target
from wowbot.preview import draw_overlay, label_for, render_placeholder


def _frame() -> np.ndarray:
    return np.full((544, 1280, 3), 40, dtype=np.uint8)


def test_draw_overlay_returns_bgr_copy_without_mutating_input() -> None:
    frame = _frame()
    out = draw_overlay(frame, [])
    assert out.shape == frame.shape
    assert out is not frame
    np.testing.assert_array_equal(frame, np.full_like(frame, 40))


def test_draw_overlay_accepts_bgra() -> None:
    bgra = np.full((544, 1280, 4), 40, dtype=np.uint8)
    out = draw_overlay(bgra, [])
    assert out.shape == (544, 1280, 3)


def test_draw_overlay_draws_hostile_box_in_red() -> None:
    frame = _frame()
    target = Target(bbox=(100, 100, 60, 30), confidence=0.9, reaction="hostile")
    out = draw_overlay(frame, [target])
    # Box border pixels are painted BGR red.
    assert out[100, 130].tolist() == [0, 0, 255]


def test_draw_overlay_unknown_reaction_falls_back_to_gray() -> None:
    frame = _frame()
    target = Target(bbox=(100, 100, 60, 30), confidence=0.5, reaction="???")
    out = draw_overlay(frame, [target])
    assert out[100, 130].tolist() == [200, 200, 200]


def test_draw_overlay_hud_strip_painted() -> None:
    frame = _frame()
    out = draw_overlay(frame, [], ["hello"])
    # The strip background is black over the gray frame.
    assert out[2, 2].tolist() == [0, 0, 0]
    # Below the strip the original frame color remains.
    assert out[60, 600].tolist() == [40, 40, 40]


def test_draw_overlay_label_above_and_inside_top_edge() -> None:
    frame = _frame()
    # Box touching the top edge: label must not be drawn off-screen.
    edge = Target(bbox=(0, 0, 50, 20), confidence=0.5, reaction="hostile")
    interior = Target(bbox=(0, 100, 50, 20), confidence=0.5, reaction="hostile")
    out = draw_overlay(frame, [edge, interior])
    assert out.shape == frame.shape


def test_render_placeholder_shape_and_text_canvas() -> None:
    canvas = render_placeholder(["a", "b"])
    assert canvas.shape == (540, 960, 3)
    # Something was drawn (not a pure black canvas).
    assert canvas.max() > 0


# --- box label: `Name Lv<level> foe|friend|neutral`, unset fields omitted ----


def test_label_full_fields() -> None:
    target = Target(bbox=(0, 0, 10, 10), reaction="hostile",
                    name="Stormscale Myrmidon", level=18)
    assert label_for(target) == "Stormscale Myrmidon Lv18 foe"


def test_label_omits_unset_name_and_level() -> None:
    target = Target(bbox=(0, 0, 10, 10), reaction="friendly", level=18)
    assert label_for(target) == "Lv18 friend"
    target = Target(bbox=(0, 0, 10, 10), reaction="neutral", name="Gizmo")
    assert label_for(target) == "Gizmo neutral"


def test_label_reaction_always_present() -> None:
    # Even with nothing read the label carries the reaction (unknown = grey).
    target = Target(bbox=(0, 0, 10, 10))  # reaction defaults to unknown
    assert label_for(target) == "unknown"
    # An unrecognized reaction string still degrades to `unknown`, not a crash.
    target = Target(bbox=(0, 0, 10, 10), reaction="???")
    assert label_for(target) == "unknown"


def test_draw_overlay_scales_before_drawing() -> None:
    frame = np.full((1440, 3440, 4), 40, dtype=np.uint8)  # BGRA live capture
    target = Target(bbox=(1000, 500, 200, 40), confidence=0.9, reaction="hostile")
    scale = 1600 / 3440
    out = draw_overlay(frame, [target], ["hud"], scale=scale)
    assert out.shape == (round(1440 * scale), 1600, 3)
    # Box drawn at scaled coordinates: top edge at y=round(500*scale).
    x0, y0 = round(1000 * scale), round(500 * scale)
    assert out[y0, x0 + 20].tolist() == [0, 0, 255]
    np.testing.assert_array_equal(frame, np.full_like(frame, 40))  # input untouched
