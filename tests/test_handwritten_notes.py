"""What the Analysis 2 rehearsal on handwritten notes found (2026-11-25): pages with no text layer, pictures made of
many segments, spikes narrower than a curve's sampling, a syllabus schedule in a Word table, slips in the notes."""

from __future__ import annotations

import math

import docx
import pytest

from animation_agent.scene import api as A
from animation_agent.scene import math_layout as M
from animation_agent.scene.layout import plan_groups
from animation_agent.scene.sandbox import run_program
from curriculum_alignment_agent.deck_kus import UploadKU
from ingestion_agent.syllabus_parser import parse_syllabus
from script_generation_agent.fidelity import SlideExample, example_problem, unreadable
from script_generation_agent.prompts import build_script_prompt
from script_generation_agent.storyboard_plan import _a_little_long
from syllabyte_common.models import with_correction

# --- curves -------------------------------------------------------------------------------------------------


def dips(levels: int):
    """f_n of the fat Cantor construction: V-shaped dips of width 1/4^i at the middle of each piece left."""
    gaps, pieces = [], [(0.0, 1.0)]
    for i in range(1, levels + 1):
        w, mids = 1 / 4**i, [(p + q) / 2 for p, q in pieces]
        pieces = [x for (p, q), c in zip(pieces, mids) for x in ((p, c - w / 2), (c + w / 2, q))]
        gaps.append((w, mids))
    return lambda x: math.prod(min(1, abs(x - c) / (w / 2)) for w, mids in gaps for c in mids)


@pytest.mark.parametrize("levels", [1, 2, 3, 4])
def test_every_narrow_dip_reaches_its_bottom_in_one_unbroken_curve(levels):
    pieces = A._pieces(dips(levels), 0, 1)
    assert len(pieces) == 1
    assert sum(y < 1e-6 for _x, y in pieces[0]) == 2**levels - 1
    assert len(pieces[0]) < 250  # only where it is needed


@pytest.mark.parametrize("f, lo, hi, n", [
    (lambda x: 1 / x, -2, 2, 2), (lambda x: 1 / (x - 0.3001), 0, 1, 2), (math.tan, 0, 6, 2),
    (lambda x: 0 if x < 0.5003 else 1, 0, 1, 2), (math.sin, 0, 6, 1), (lambda x: math.atan(500 * (x - 0.5)), 0, 1, 1),
])
def test_a_curve_breaks_at_a_pole_or_a_jump_and_nowhere_else(f, lo, hi, n):
    assert len(A._pieces(f, lo, hi)) == n


def test_a_pole_is_not_followed_past_its_samples():
    assert max(abs(y) for p in A._pieces(lambda x: 1 / (x - 0.3001), 0, 1) for _x, y in p) < 200


# --- many segments as one thing --------------------------------------------------------------------------------

CANTOR = """
a = axes('a', x=(0, 1), y=(-5.5, 0.5), yaxis=False, title='C_0 to C_5')
segs = [(0.0, 1.0)]
for n in range(6):
    a.lines('c' + str(n), [((l, -n), (r, -n)) for l, r in segs], style='visited', label='C_' + str(n))
    snap('stage ' + str(n), name='s' + str(n))
    segs = [p for l, r in segs for p in ((l, l + (r - l) / 3), (r - (r - l) / 3, r))]
for _ in range(1):
    snap('end', name='end')
"""


def test_a_cantor_set_draws_every_stage_without_a_y_axis():
    result = run_program(CANTOR)
    assert result.ok, result.error
    items = result.snapshots[-1]["views"]["a"]["items"]
    assert [len(items[f"c{n}"]["pieces"]) for n in range(6)] == [1, 2, 4, 8, 16, 32]
    lay = plan_groups(result.snapshots, 3.9, 4.8, 2.4)[0][1].math["a"]
    assert not lay.yticks and lay.ylabel is None
    assert lay.xaxis_y == lay.box[2]  # along the bottom, clear of the rows


def test_the_limit_on_things_says_how_to_draw_many_segments():
    result = run_program("a = axes('a', x=(0, 1), y=(0, 1))\nfor k in range(13):\n    a.line(k, (0, 0), (1, 1))\nsnap()")
    assert not result.ok and "a.lines(" in result.error
    result = run_program("a = axes('a', x=(0, 1), y=(0, 1))\na.lines('l', [((0, 0), (1, 1))] * 65)\nsnap()")
    assert not result.ok and "1-64 segments" in result.error


def test_a_lone_underscore_is_allowed_but_not_a_private_name():
    assert run_program("for _ in range(2):\n    pass\ncells('c', [1])\nsnap()").ok
    assert not run_program("x = [].__class__\nsnap()").ok
    assert not run_program("_x = 1\nsnap()").ok


@pytest.mark.parametrize("label, shown, low", [
    ("C_0", "C₀", []), ("x_n", "xn", [1]), ("f_n on [0,1]", "fn on [0,1]", [1]), ("E_max", "E_max", []),
    ("F_12", "F₁₂", []), ("x^2", "x²", []), ("a_i+b_i", "ai+bi", [1, 4]), ("my_var", "my_var", []),
])
def test_subscripts_in_labels(label, shown, low):
    assert M.pretty(label) == shown and M.lowered(label) == low


@pytest.mark.parametrize("label, shown, high", [
    ("e^-x", "e⁻x", [(2, 1)]), ("e^-x^2", "e⁻x²", [(2, 1), (3, 2)]), ("e^-x2", "e⁻x²", [(2, 1), (3, 2)]),
    ("1/x^p", "1/xp", [(3, 1)]), ("1/x^p, x from 1", "1/xp, x from 1", [(3, 1)]), ("e^-2x", "e⁻²x", [(3, 1)]),
    ("x^n", "xⁿ", []), ("a^nb^n", "aⁿbⁿ", []), ("x^2y", "x²y", []), ("2^n-1", "2ⁿ-1", []), ("x^-1", "x⁻¹", []),
    ("e^-x/2", "e^-x/2", []), ("t^(1-p)", "t^(1-p)", []), ("e^xy", "e^xy", []),
])
def test_powers_that_are_letters(label, shown, high):
    assert M.pretty(label) == shown and M.raised(label) == high


# --- pages with no text ----------------------------------------------------------------------------------------


def picture(program: str):
    return [[[f'p = Picture(program=["{program}"])']]]


def test_numbers_are_not_compared_with_a_page_that_has_no_text():
    declared = SlideExample(slide=4, own=False, functions=[], numbers=["1/3"])
    drawn = picture("a.line('l', (0, 0), (1 / 3, 0))")
    blank = "[0ab1-3 — slide 4]\n"
    typed = "[deck — slide 4]\nThe middle third is cut out of the interval from 0 to 2"
    assert unreadable(blank) and not unreadable(typed)
    assert example_problem(declared, drawn, blank) is None
    assert "1/3 is not on the slides" in example_problem(declared, drawn, typed).message


def test_a_deck_of_typed_and_handwritten_pages_is_not_compared_either():
    assert unreadable("[d — slide 1]\nA typed page about limits.\n\n[d — slide 2]\n")


def test_a_number_the_picture_leaves_out_is_still_a_problem():
    declared = SlideExample(slide=4, own=False, functions=[], numbers=["1/3"])
    assert "not in the picture" in example_problem(declared, picture("a.line('l', (0, 0), (5, 0))"), "[d — slide 4]\n").message


# --- the syllabus ----------------------------------------------------------------------------------------------


def test_a_word_syllabus_keeps_its_schedule_table_in_place(tmp_path):
    d = docx.Document()
    d.add_paragraph("Course Schedule")
    table = d.add_table(rows=2, cols=3)
    for row, texts in zip(table.rows, (("Week", "Topic", "Reading"), ("1", "Cantor Set", ""))):
        for cell, text in zip(row.cells, texts):
            cell.text = text
    d.add_paragraph("Grading")
    d.save(tmp_path / "s.docx")
    assert parse_syllabus(tmp_path / "s.docx").full_text.splitlines() == [
        "Course Schedule", "Week | Topic | Reading", "1 | Cantor Set", "Grading"]


# --- slips in the notes ----------------------------------------------------------------------------------------


def ku(**kw) -> UploadKU:
    return UploadKU(**{"id": "ku-a", "title": "T", "summary": "S", "bloom_level": "understand", "cognitive_load": "low",
                       "visual_idea": "v", "short_worthiness": 3, "short_worthiness_reason": "r", "short_title": "T", **kw})


def test_a_correction_reaches_the_writers_and_an_older_ku_has_none():
    assert with_correction(ku(), "slides") == "slides"
    fixed = ku(correction="The slides say every unbounded set has infinite length; the integers have length 0.")
    assert "the integers have length 0" in build_script_prompt(fixed, "slides")
    assert UploadKU.model_validate(fixed.model_dump()).correction


@pytest.mark.parametrize("words, kept", [(34, True), (40, True), (41, False)])
def test_a_line_a_little_over_the_limit_does_not_fail_the_video(words, kept):
    assert _a_little_long(f"segment 2 (deliver) beat 1 has {words} words, max 32 (one sentence per beat)") is kept
    assert not _a_little_long("segment 2 (deliver) beat 1 has no visual")


def check(monkeypatch, answer):
    from curriculum_alignment_agent import deck_kus
    from syllabyte_common.models import Slide, SlideDeck

    def fake(**kw):
        if isinstance(answer, Exception):
            raise answer
        return deck_kus.KuChecks(checks=[deck_kus.KuCheck(**{"attempt": "", "title": "", "summary": "", "visual_idea": "",
                                                             "correction": "", **c}) for c in answer])

    monkeypatch.setattr(deck_kus, "structured", fake)
    deck = SlideDeck(name="d", source_path="d.pdf", slides=[Slide(deck_name="d", slide_number=1, text="t")], has_images=False)
    return deck_kus.check_kus([ku(), ku(id="ku-b", correction="old")], deck)


def test_the_check_rewrites_a_false_unit_and_keeps_a_true_one(monkeypatch):
    a, b = check(monkeypatch, [{"id": "ku-a", "holds": False, "summary": "true", "correction": "why"}, {"id": "ku-b", "holds": True}])
    assert (a.title, a.summary, a.correction) == ("T", "true", "why")
    assert (b.summary, b.correction) == ("S", "old")


def test_a_failed_check_leaves_the_units_as_they_were(monkeypatch):
    assert [k.summary for k in check(monkeypatch, RuntimeError("overloaded"))] == ["S", "S"]
    assert [k.summary for k in check(monkeypatch, [])] == ["S", "S"]


def teasers(monkeypatch, answer):
    from curriculum_alignment_agent import deck_kus

    def fake(**kw):
        if isinstance(answer, Exception):
            raise answer
        return deck_kus.KuTeasers(teasers=[deck_kus.KuTeaser(id=i, teaser=t) for i, t in answer])

    monkeypatch.setattr(deck_kus, "structured", fake)
    return deck_kus.write_teasers([ku(), ku(id="ku-b"), ku(id="ku-c"), ku(id="ku-d")])


def test_a_teaser_that_gives_the_result_away_is_left_out(monkeypatch):
    got = teasers(monkeypatch, [
        ("ku-a", "How much  the average alone tells you about a very large value."),
        ("ku-b", "The chance of a value of at least a is at most E[X]/a."),
        ("ku-c", "With mean 2, a value of 10 or more has chance 1/5 at most."),
        ("ku-x", "A topic that is not in the deck."),
    ])
    assert got == {"ku-a": "How much the average alone tells you about a very large value."}


def test_no_teasers_when_the_call_fails(monkeypatch):
    assert teasers(monkeypatch, RuntimeError("overloaded")) == {}


def test_every_row_of_a_construction_keeps_its_label_beside_a_formula():
    result = run_program("""
a = axes('a', x=(0, 1), y=(-3.6, 0.6), yaxis=False, title='C_0 to C_3')
f = formula('f')
segs = [(0.0, 1.0)]
for n in range(4):
    a.lines('c' + str(n), [((l, -n), (r, -n)) for l, r in segs], label='C_' + str(n))
    f.add(r'\\\\frac{2^n}{3^n}')
    snap('stage ' + str(n), name='s' + str(n))
    segs = [p for l, r in segs for p in ((l, l + (r - l) / 3), (r - (r - l) / 3, r))]
""".replace("\\\\\\\\", "\\\\"))
    assert result.ok, result.error
    for _ids, lay in plan_groups(result.snapshots, 3.9, 4.8, 2.4):
        ax = lay.math["a"]
        assert not ax.dropped
        assert all(c[0] < ax.box[0] for c in ax.labels.values())  # at each row's left


def test_where_finds_exact_intervals():
    pieces = A.where(lambda x: 1.5 <= 1.5 + math.sin(2.5 * x) < 2, 0, 6)
    assert len(pieces) == 5
    assert sum(e - s for s, e in pieces) == pytest.approx(5 * math.asin(0.5) / 2.5, abs=1e-6)
    assert A.where(lambda x: x > 1, 0, 3) == [(pytest.approx(1), 3)]
    assert A.where(lambda x: 1 / x > 0, 0, 1) == [(pytest.approx(0, abs=1e-9), 1)]
    assert A.where(lambda x: False, 0, 1) == []


def test_only_a_short_first_name_stands_at_a_rows_left():
    result = run_program("""
a = axes('a', x=(0, 1), y=(-2, 0.6), yaxis=False)
a.lines('c0', [((0, 0), (1, 0))], label='C_0')
a.lines('gone', [((0.33, 0), (0.66, 0))], label='gap', style='red')
a.lines('c1', [((0, -1), (0.33, -1)), ((0.66, -1), (1, -1))], label='1/3..2/3')
snap('s')
""")
    lay = plan_groups(result.snapshots, 3.9, 4.8, 2.4)[0][1].math["a"]
    left = [key for (key, _t), c in lay.labels.items() if c[0] < lay.box[0]]
    assert left == ["c0"]
    assert lay.box[0] < -1.2  # no wide margin


# --- the planner's fallback at level 1 ---------------------------------------------------------------------------


def test_a_plan_too_large_to_compile_is_asked_for_as_a_list(monkeypatch):
    from script_generation_agent import storyboard_plan as P
    from script_generation_agent.storyboard import skeleton

    plan = skeleton(1, True)
    asked = []

    def fake(*, schema, content, **kw):
        asked.append(schema.__name__)
        if schema.__name__ == "PicturePlanBoard":
            raise RuntimeError("Error code: 400 - The compiled grammar is too large, which would cause performance issues.")
        names = [f"{s.key}.{b.key(k)}" for s in plan for k, b in enumerate(s.beats, 1)]
        assert all(n in content[0]["text"] for n in names)
        return schema.model_validate({
            "title": "t", "colour_key": [], "segments": [{"segment": s.key, "source_refs": [], "sketches": []} for s in plan],
            "slide_example": {"slide": 1, "functions": [], "numbers": [], "own": False},
            "beats": [{"beat": n, "draw": ["p.step()"], "point": n} for n in names[:-1]]})  # the last one left out

    monkeypatch.setattr(P, "structured", fake)
    board = P._ask_plan(plan, content_head="plan", images=[], slide_example=True, stage="s", ku_id="ku-a")
    assert asked == ["PicturePlanBoard", "ListedPlanBoard"]
    first, last = plan[0], plan[-1]
    assert getattr(getattr(board, first.key), first.beats[0].key(1)).draw == ["p.step()"]
    assert getattr(getattr(board, last.key), last.beats[-1].key(len(last.beats))).draw == []
    P.plan_to_script(board, plan, ku(source_refs=[{"deck_name": "d", "slide_number": 1}]))


def test_another_error_is_not_retried_as_a_list(monkeypatch):
    from script_generation_agent import storyboard_plan as P
    from script_generation_agent.storyboard import skeleton

    def fake(**kw):
        raise RuntimeError("overloaded")

    monkeypatch.setattr(P, "structured", fake)
    with pytest.raises(RuntimeError, match="overloaded"):
        P._ask_plan(skeleton(1, True), content_head="plan", images=[], slide_example=True, stage="s", ku_id="ku-a")
