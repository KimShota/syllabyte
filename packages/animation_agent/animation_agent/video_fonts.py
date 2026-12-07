"""
The fonts a video's text is drawn in, from files in this package (fonts/), so the same text is the same width on any
machine.

Manim's Text with no font takes the system's default serif: Times New Roman on a Mac, DejaVu Serif on the worker
(deploy/worker/setup.sh installs only fonts-dejavu-core). DejaVu Serif runs 1.2-1.34x wider, and the layouts size
boxes, table cells and labels from widths measured on Times (math_layout.text_width), so on the worker labels ran
out of their boxes and over their neighbours ("Encoder" past its box, "gamma" into the next cell). Liberation Serif
has Times New Roman's widths and Liberation Mono has Menlo's, both under the SIL Open Font License
(fonts/LICENSE-Liberation.txt).

Every scene imports animation_agent.layout, which calls use_video_fonts() once, before any text is made.
"""

from __future__ import annotations

from pathlib import Path

SERIF = "Liberation Serif"
MONO = "Liberation Mono"
_FILES = ("LiberationSerif-Regular.ttf", "LiberationMono-Regular.ttf")
_done = False


def use_video_fonts() -> None:
    """Registers the bundled fonts with Pango and makes the serif every Text's default (a font named in a call, e.g.
    MONO for code, still wins)."""
    global _done
    if _done:
        return
    import manimpango
    from manim import MarkupText, Text

    folder = Path(__file__).parent / "fonts"
    for name in _FILES:
        if not manimpango.register_font(str(folder / name)):
            raise RuntimeError(f"could not load the video font {name}")
    for cls in (Text, MarkupText):  # Paragraph is made of MarkupText
        cls.set_default(font=SERIF)
    _done = True


__all__ = ["MONO", "SERIF", "use_video_fonts"]
