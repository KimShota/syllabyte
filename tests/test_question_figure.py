"""A pre-check question's figure (assessment_agent/question_figure.py): drawn by code from the writer's data. No LLM calls."""

from __future__ import annotations

import math

import pytest

from assessment_agent.bank import BankMCQ, KuBankGen, assemble_ku_items
from assessment_agent.bank_writing import BANK_SYSTEM, PRECHECK_CRITIC_CHECKS, TIER_TASKS
from assessment_agent.item_writing import mcq_text
from assessment_agent.question_figure import (
    FigureEdge,
    FigureSeries,
    QuestionFigure,
    curve,
    figure_problems,
    figure_text,
    render_figure,
)
from assessment_agent.question_writing import QuestionGen, question_item

NORMAL = QuestionFigure(kind="chart", x_label="x", y_label="density", x_range=[-4, 4],
                        series=[FigureSeries(kind="line", expr="exp(-x**2/2)/sqrt(2*pi)")])
BARS = QuestionFigure(kind="chart", categories=["A", "B", "C"], series=[FigureSeries(kind="bars", x=[0, 1, 2], y=[3, 5, 2])])
GRAPH = QuestionFigure(kind="graph", directed=True, nodes=["s", "a", "t"],
                       edges=[FigureEdge(source="s", target="a", label="4"), FigureEdge(source="a", target="t", label="1")])
TREE = QuestionFigure(kind="graph", tree=True, nodes=["8", "3", "10"], edges=[FigureEdge(source="8", target="3"), FigureEdge(source="8", target="10")])


@pytest.mark.parametrize("figure", [NORMAL, BARS, GRAPH, TREE])
def test_each_kind_draws_as_a_small_svg_with_its_text_as_text(figure):
    assert figure_problems(figure) == []
    svg = render_figure(figure)
    assert svg.startswith("<svg") and len(svg) < 40_000 and "<metadata>" not in svg
    assert "<text" in svg and "DejaVu" not in svg  # the phone draws labels in its own sans-serif, not as paths
    assert render_figure(figure) == svg  # the same figure, the same SVG


def test_a_curve_is_computed_by_code_with_gaps_where_it_is_undefined():
    xs, ys = curve("1/x", -1, 1, n=3)
    assert xs == [-1, 0, 1] and ys == [-1.0, None, 1.0]
    _, ys = curve("x^2", 0, 2, n=3)  # ^ read as a power
    assert ys == [0.0, 1.0, 4.0]
    assert math.isclose(curve("exp(-x**2/2)/sqrt(2*pi)", 0, 0, n=2)[1][0], 1 / math.sqrt(2 * math.pi))


@pytest.mark.parametrize("expr", ["__import__('os').system('ls')", "x.real", "open('f')", "[x for x in ()]", "lambda: 1"])
def test_an_expression_runs_only_arithmetic(expr):
    with pytest.raises((ValueError, SyntaxError)):
        curve(expr, 0, 1)


@pytest.mark.parametrize("figure, problem", [
    (QuestionFigure(kind="chart"), "1 to 4 series"),
    (QuestionFigure(kind="chart", series=[FigureSeries(kind="points", x=[1, 2], y=[1])]), "same length"),
    (QuestionFigure(kind="chart", series=[FigureSeries(kind="bars", expr="x")]), "must be kind 'line'"),
    (QuestionFigure(kind="chart", series=[FigureSeries(kind="line", expr="sqrt(-1-x*x)")]), "undefined everywhere"),
    (QuestionFigure(kind="chart", x_range=[2, 1], series=[FigureSeries(kind="line", x=[1], y=[1])]), "low < high"),
    (QuestionFigure(kind="chart", categories=["A", "B"], series=[FigureSeries(kind="bars", x=[1, 2], y=[1, 2])]), "x = 0, 1, 2"),
    (QuestionFigure(kind="chart", x_label="a label far too long for a phone", series=[FigureSeries(kind="line", x=[1], y=[1])]), "at most 24"),
    (QuestionFigure(kind="graph", nodes=["a"]), "2 to 15 distinct nodes"),
    (QuestionFigure(kind="graph", nodes=["a", "b"], edges=[FigureEdge(source="a", target="z")]), "aren't in nodes: z"),
    (QuestionFigure(kind="graph", tree=True, nodes=["a", "b", "c"], edges=[FigureEdge(source="a", target="b")]), "form a tree"),
])
def test_a_figure_that_would_mislead_or_not_draw_is_sent_back(figure, problem):
    assert any(problem in p for p in figure_problems(figure)), figure_problems(figure)


def test_the_reviewer_reads_the_figure_as_its_data():
    assert figure_text(BARS) == "a chart; bars (A, 3), (B, 5), (C, 2)"
    assert figure_text(GRAPH) == "a graph; directed graph with nodes s, a, t; edges s -> a (4), a -> t (1)"
    m = BankMCQ(stem="Which bar is tallest?", options=["A", "B", "C"], correct_index=1, explanation="B is 5.", figure=BARS)
    assert "figure shown with the question: a chart; bars (A, 3)" in mcq_text("q1", m)


def test_the_stored_question_carries_the_drawn_figure_and_its_words():
    m = BankMCQ(stem="Which bar is tallest?", options=["A", "B", "C"], correct_index=1, explanation="B is 5.", figure=BARS)
    item = question_item("q1", "ku-x", "applied", QuestionGen(question=m, slides=[2]), beta=0.0, target_index=0, deck_name="d")
    assert item.figure_svg.startswith("<svg") and item.figure_alt == figure_text(BARS)
    plain = m.model_copy(update={"figure": QuestionFigure()})  # kind "none": no figure
    items = assemble_ku_items("ku-x", "t", KuBankGen(basic=plain, applied=m, advanced=plain, slides=[2], ku_difficulty=0))
    assert [i.figure_svg is not None for i in items] == [False, True, False]


def test_the_schema_the_writer_fills_stays_under_the_api_limits():
    # Structured outputs allow at most 24 optional and 16 nullable or union fields per response schema
    # ("Schema is too complex" otherwise); the bank asks for three questions, each with a figure, in one response.
    import sys
    from pathlib import Path

    from anthropic.lib._parse._transform import transform_schema
    from pydantic import TypeAdapter

    sys.path.insert(0, str(Path(__file__).parent))
    from schema_limits import optional_and_union_fields

    for model in (KuBankGen, QuestionGen):
        optional, union = optional_and_union_fields(transform_schema(TypeAdapter(model).json_schema()))
        assert optional <= 24 and union <= 16, (model.__name__, optional, union)


def test_the_writer_is_told_to_be_short_to_need_no_paper_and_when_to_draw():
    assert "never exceed 40" in BANK_SYSTEM and "without pen and paper" in BANK_SYSTEM
    assert "never listed in the stem" in BANK_SYSTEM and "graph edge list" not in BANK_SYSTEM
    assert "compute with it" not in TIER_TASKS["applied"] and "one or two mental steps" in TIER_TASKS["applied"]
    assert "(14) it can be answered in the head" in PRECHECK_CRITIC_CHECKS and "(15) a figure" in PRECHECK_CRITIC_CHECKS
