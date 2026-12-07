"""
Text stays inside its box (pilot phone screenshots 2026-12-07, "Diffusion transformer" and "CLIP encoders"): on the
worker, Manim's default serif was DejaVu Serif, 1.2-1.34x wider than the widths the layouts size boxes from, so
labels ran past their boxes and over neighbouring cells. The videos now draw in bundled fonts (video_fonts.py), and a
label an estimate still falls short for is shrunk into its box (draw._fit).
"""

from __future__ import annotations

import pytest

from animation_agent.scene import layout as L
from animation_agent.scene.sandbox import run_program

DIALOGUE = (3.9, 4.8, 2.4)

# shortened copies of the screenshots' pictures
ENCODER = """f = flow('f', direction='down')
f.box('xt', 'x_t', layer=0)
f.box('t', 't', layer=0)
f.box('enc', 'Encoder', layer=1)
f.box('n', 'noise', layer=2)
f.arrow('xt', 'enc'); f.arrow('t', 'enc'); f.arrow('enc', 'n')
snap('encoder')"""

CLIP = """f = flow('f', direction='down')
f.box('img', 'image x', shape='round', layer=0)
f.box('cap', 'caption c', shape='round', layer=0)
f.box('vit', 'ViT: 9 patches', layer=1)
f.box('llm', 'LLM', layer=1)
f.box('d', 'shared space d', shape='cloud', layer=2)
f.arrow('img', 'vit'); f.arrow('cap', 'llm'); f.arrow('vit', 'd'); f.arrow('llm', 'd', label='g(c)')
snap('clip')"""

GATES = """g = grid('g', [['gamma', 'gamma'], ['beta', 'beta'], ['alpha', 'alpha']], col_names=['attn', 'FF'],
         title='6 outputs')
snap('gates')"""


def _parts(source: str):
    from animation_agent.scene.draw import PictureRunner

    result = run_program(source)
    assert result.ok, result.error
    runner = PictureRunner(None, result.snapshots, DIALOGUE)
    return runner, runner.parts(0)


def test_the_videos_draw_in_the_bundled_fonts():
    from manim import Text

    from animation_agent.scene import draw  # noqa: F401  (registers the fonts)
    from animation_agent.video_fonts import MONO, SERIF

    assert Text("Encoder", font_size=30).font == SERIF
    assert draw.MONO == MONO


@pytest.mark.parametrize("source", [ENCODER, CLIP], ids=["encoder", "clip"])
def test_every_box_label_stays_inside_its_box(source):
    runner, parts = _parts(source)
    lay = runner.layout.math["f"]
    boxes = {k.split(":")[-1]: m for k, m in parts.items() if ":box:" in k}
    assert boxes
    for key, group in boxes.items():
        _c, w, _h = lay.boxes[key]
        shape, text = group.submobjects[0], group.submobjects[1]
        assert text.width <= w - 0.1, f"{key}: label {text.width:.2f} wide in a box {w:.2f} wide"
        assert shape.get_left()[0] < text.get_left()[0] and text.get_right()[0] < shape.get_right()[0], key


def test_every_table_value_and_heading_stays_inside_its_column():
    runner, parts = _parts(GATES)
    lay: object = runner.layout.math["g"]
    for k, m in parts.items():
        if ":val:" in k or ":colname:" in k:
            c = int(k.split(":")[-1].split(",")[-1])
            assert m.width <= lay.w[c] - 0.1, f"{k}: {m.width:.2f} wide in a column {lay.w[c]:.2f} wide"


def test_a_label_too_wide_for_its_room_is_shrunk_but_never_below_the_smallest_legible_font():
    from manim import Text

    from animation_agent.layout_audit import MIN_FONT_SIZE
    from animation_agent.scene.draw import _fit

    wide = Text("a long label here", font_size=30)
    room = wide.width * 0.95  # 5% short: within what may be shrunk
    assert _fit(wide, room, 30).width <= room + 1e-6
    tiny = _fit(Text("a long label here", font_size=30), 0.5, 30)
    assert tiny.font_size >= MIN_FONT_SIZE - 0.5
