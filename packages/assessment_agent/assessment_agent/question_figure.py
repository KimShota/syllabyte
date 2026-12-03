"""
A pre-check question's figure: the graph, chart or network a question asks the student to read, so its stem can stay
short instead of describing it in words.

The question writer gives the figure's data in the same call as the question (`QuestionFigure`, no extra model call);
code draws it (`render_figure`) as a small SVG stored with the question, which the phone draws as it draws formulas
(apps/mobile QuestionFigure, react-native-svg). Code computes every point from the data, so the picture and the keyed
answer can't disagree, and the reviewer checks the figure as text (`figure_text`), without paying for an image.
"""

from __future__ import annotations

import ast
import io
import math
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_POINTS = 60
MAX_BARS = 20
MAX_SERIES = 4
MAX_NODES = 15
MAX_EDGES = 30
MAX_LABEL_CHARS = 24
MAX_TITLE_CHARS = 40
CURVE_SAMPLES = 240

# the app's light question card (apps/mobile theme tokens): ink, then a colour for each series
INK = "#1a1b23"
MUTED = "#797586"
COLOURS = ["#5b3fd6", "#006b5d", "#b3261e", "#733100"]


def _require_all(schema: dict) -> None:
    """The writer fills in every field, empty when unused: the API caps a response schema at 24 optional and 16 nullable
    fields in all, and the bank asks for three questions in one response (structured outputs' complexity limits)."""
    schema["required"] = list(schema.get("properties", {}))


class FigureSeries(BaseModel):
    model_config = ConfigDict(json_schema_extra=_require_all)

    kind: Literal["line", "bars", "points"] = Field(description="line joins the points (or draws expr); bars; points: a scatter")
    label: str = Field(default="", description="Its name in the legend, or empty for a single series")
    x: list[float] = Field(default_factory=list, description="x of each point or bar; empty for a curve from expr")
    y: list[float] = Field(default_factory=list, description="y of each point or bar height; empty for a curve from expr")
    expr: str = Field(default="", description="For a curve instead of points: y as a Python expression in x, "
                                              "e.g. 'exp(-x**2/2)/sqrt(2*pi)'; empty otherwise")


class FigureEdge(BaseModel):
    model_config = ConfigDict(json_schema_extra=_require_all)

    source: str
    target: str
    label: str = Field(default="", description="A weight or name drawn on the edge, or empty")


class QuestionFigure(BaseModel):
    """What the writer gives: a chart (series on axes), a graph (nodes and edges), or none. Unused fields stay empty."""

    model_config = ConfigDict(json_schema_extra=_require_all)

    kind: Literal["none", "chart", "graph"] = Field(default="none", description="none: the question has no figure")
    title: str = ""
    # a chart
    x_label: str = ""
    y_label: str = ""
    x_range: list[float] = Field(default_factory=list, description="[low, high], or empty to fit the data")
    y_range: list[float] = Field(default_factory=list, description="[low, high], or empty to fit the data")
    categories: list[str] = Field(default_factory=list, description="Names for bars at x = 0, 1, 2, ... instead of numbers")
    series: list[FigureSeries] = Field(default_factory=list)
    # a graph
    nodes: list[str] = Field(default_factory=list)
    edges: list[FigureEdge] = Field(default_factory=list)
    directed: bool = False
    tree: bool = Field(default=False, description="Draw it as a tree from the first node down")


# ---- the expression of a curve --------------------------------------------------------------------------------------

_FUNCS = {name: getattr(math, name) for name in ("sin", "cos", "tan", "exp", "log", "sqrt", "floor", "ceil", "atan", "log10", "log2")}
_FUNCS["abs"] = abs
_CONSTS = {"pi": math.pi, "e": math.e}
_OPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.USub, ast.UAdd, ast.Mod, ast.FloorDiv)


def _check_expr(node: ast.AST) -> None:
    """Only arithmetic on x, numbers, pi, e and the functions above: nothing else runs."""
    if isinstance(node, ast.Expression):
        return _check_expr(node.body)
    if isinstance(node, ast.BinOp) and isinstance(node.op, _OPS):
        _check_expr(node.left)
        _check_expr(node.right)
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, _OPS):
        _check_expr(node.operand)
    elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS and not node.keywords:
        for a in node.args:
            _check_expr(a)
    elif isinstance(node, ast.Name) and (node.id == "x" or node.id in _CONSTS):
        return
    elif isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return
    else:
        raise ValueError(f"only arithmetic on x is allowed, not {ast.dump(node)[:40]}")


def curve(expr: str, lo: float, hi: float, n: int = CURVE_SAMPLES) -> tuple[list[float], list[float | None]]:
    """The curve y = expr(x) over [lo, hi]; None where it is undefined (a gap, not an error)."""
    tree = ast.parse(expr.replace("^", "**"), mode="eval")
    _check_expr(tree)
    code = compile(tree, "<figure>", "eval")
    xs = [lo + (hi - lo) * k / (n - 1) for k in range(n)]
    ys: list[float | None] = []
    for x in xs:
        try:
            y = float(eval(code, {"__builtins__": {}}, {**_FUNCS, **_CONSTS, "x": x}))  # noqa: S307 (checked above)
            ys.append(y if math.isfinite(y) else None)
        except (ValueError, ZeroDivisionError, OverflowError):
            ys.append(None)
    return xs, ys


# ---- what is wrong with a figure ------------------------------------------------------------------------------------

def _x_extent(f: QuestionFigure) -> tuple[float, float]:
    if f.x_range:
        return f.x_range[0], f.x_range[1]
    xs = [x for s in f.series for x in s.x]
    return (min(xs), max(xs)) if xs else (-5.0, 5.0)


def figure_problems(f: QuestionFigure) -> list[str]:
    """What the code can see is wrong with a figure, worded for the rewrite."""
    if f.kind == "none":
        return []
    out = []
    long = [t for t in (f.x_label, f.y_label, *(s.label for s in f.series), *f.categories, *f.nodes,
                        *(e.label for e in f.edges)) if t and len(t) > MAX_LABEL_CHARS]
    if long:
        out.append(f"figure labels must be at most {MAX_LABEL_CHARS} characters ({', '.join(repr(t) for t in long[:3])})")
    if f.title and len(f.title) > MAX_TITLE_CHARS:
        out.append(f"the figure's title must be at most {MAX_TITLE_CHARS} characters")
    for name, r in (("x_range", f.x_range), ("y_range", f.y_range)):
        if r and (len(r) != 2 or not r[0] < r[1]):
            out.append(f"the figure's {name} must be [low, high] with low < high")
    if f.kind == "chart":
        if not f.series or len(f.series) > MAX_SERIES:
            out.append(f"a chart needs 1 to {MAX_SERIES} series")
        for i, s in enumerate(f.series):
            name = f"series {i + 1}"
            if s.expr:
                if s.kind != "line":
                    out.append(f"{name}: a curve from expr must be kind 'line'")
                lo, hi = _x_extent(f)
                try:
                    _, ys = curve(s.expr, lo, hi)
                    if not any(y is not None for y in ys):
                        out.append(f"{name}: its expr is undefined everywhere on the x range")
                except (SyntaxError, ValueError) as e:
                    out.append(f"{name}: its expr can't be drawn ({e}); write y as arithmetic in x")
            elif not s.x or len(s.x) != len(s.y):
                out.append(f"{name}: give x and y of the same length, or an expr")
            elif len(s.x) > (MAX_BARS if s.kind == "bars" else MAX_POINTS):
                out.append(f"{name}: at most {MAX_BARS} bars or {MAX_POINTS} points")
            elif not all(math.isfinite(v) for v in (*s.x, *s.y)):
                out.append(f"{name}: every number must be finite")
        if f.categories:
            bars = [s for s in f.series if s.kind == "bars"]
            if not bars or any(sorted(s.x) != [float(k) for k in range(len(f.categories))] for s in bars):
                out.append("categories name bars at x = 0, 1, 2, ...: give each bar series those x values, one per category")
    else:
        if not 2 <= len(f.nodes) <= MAX_NODES or len(set(f.nodes)) != len(f.nodes):
            out.append(f"a graph needs 2 to {MAX_NODES} distinct nodes")
        if len(f.edges) > MAX_EDGES:
            out.append(f"a graph has at most {MAX_EDGES} edges")
        missing = sorted({n for e in f.edges for n in (e.source, e.target)} - set(f.nodes))
        if missing:
            out.append(f"edges name nodes that aren't in nodes: {', '.join(missing[:5])}")
        if f.tree and not out:
            import networkx as nx

            g = nx.Graph([(e.source, e.target) for e in f.edges])
            g.add_nodes_from(f.nodes)
            if not nx.is_tree(g):
                out.append("tree=true needs the edges to form a tree (connected, no cycles)")
    if not out:
        try:
            render_figure(f)
        except Exception as e:  # noqa: BLE001
            out.append(f"the figure can't be drawn ({type(e).__name__}: {e})")
    return out


# ---- the figure as the reviewer reads it ----------------------------------------------------------------------------

def _num(v: float) -> str:
    return f"{v:g}"


def figure_text(f: QuestionFigure) -> str:
    """The figure in words and numbers, for the reviewer and for a screen reader: everything it shows."""
    parts = [f"a {'graph' if f.kind == 'graph' else 'chart'}" + (f" titled {f.title!r}" if f.title else "")]
    if f.kind == "chart":
        if f.x_label or f.y_label:
            parts.append(f"x-axis {f.x_label or 'x'}, y-axis {f.y_label or 'y'}")
        for s in f.series:
            name = f"{s.label}: " if s.label else ""
            if s.expr:
                lo, hi = _x_extent(f)
                parts.append(f"{name}the curve y = {s.expr} for x from {_num(lo)} to {_num(hi)}")
            else:
                xs = [f.categories[int(x)] if f.categories and float(x).is_integer() and 0 <= x < len(f.categories) else _num(x)
                      for x in s.x]
                kind = {"bars": "bars", "points": "points", "line": "a line through"}[s.kind]
                parts.append(f"{name}{kind} " + ", ".join(f"({x}, {_num(y)})" for x, y in zip(xs, s.y)))
    else:
        arrow = " -> " if f.directed else " - "
        parts.append(f"{'directed ' if f.directed else ''}{'tree' if f.tree else 'graph'} with nodes {', '.join(f.nodes)}")
        parts.append("edges " + ", ".join(e.source + arrow + e.target + (f" ({e.label})" if e.label else "") for e in f.edges))
    return "; ".join(parts)


def drawn(f: QuestionFigure | None) -> QuestionFigure | None:
    """The figure to show with a question, or None when it has none."""
    return f if f is not None and f.kind != "none" else None


# ---- drawing --------------------------------------------------------------------------------------------------------

def _clean_svg(svg: str) -> str:
    """Matplotlib's SVG without what the phone doesn't need: the metadata block, the XML prologue and the doctype."""
    svg = re.sub(r"<\?xml[^>]*\?>\s*", "", svg)
    svg = re.sub(r"<!DOCTYPE[^>]*>\s*", "", svg)
    svg = re.sub(r"<metadata>[\s\S]*?</metadata>\s*", "", svg)
    # matplotlib names a list of desktop fonts (DejaVu Sans, ...) a phone doesn't have: let it use its own sans-serif
    svg = re.sub(r"font-family: [^;\"]*", "font-family: sans-serif", svg)
    return svg.strip()


def _tree_positions(f: QuestionFigure) -> dict[str, tuple[float, float]]:
    """A tree from its first node down, each level a row, leaves spread evenly."""
    children: dict[str, list[str]] = {n: [] for n in f.nodes}
    root, seen, order = f.nodes[0], {f.nodes[0]}, [f.nodes[0]]
    adjacent: dict[str, list[str]] = {n: [] for n in f.nodes}
    for e in f.edges:
        adjacent[e.source].append(e.target)
        adjacent[e.target].append(e.source)
    for n in order:
        for m in adjacent[n]:
            if m not in seen:
                seen.add(m)
                children[n].append(m)
                order.append(m)
    pos: dict[str, tuple[float, float]] = {}
    next_x = [0.0]

    def place(n: str, depth: int) -> float:
        if not children[n]:
            x = next_x[0]
            next_x[0] += 1
        else:
            xs = [place(c, depth + 1) for c in children[n]]
            x = (xs[0] + xs[-1]) / 2
        pos[n] = (x, -depth)
        return x

    place(root, 0)
    return pos


def _graph_positions(g) -> dict:
    """Nodes spread evenly (Kamada-Kawai; spring layout bunched some), starting from a drawing with no crossing edges
    when the graph has one, so a planar graph isn't drawn tangled. Deterministic: the same graph, the same picture."""
    import networkx as nx

    planar, _ = nx.check_planarity(g)
    start = nx.planar_layout(g) if planar else nx.circular_layout(g)
    return nx.kamada_kawai_layout(g, pos=start)


def render_figure(f: QuestionFigure) -> str:
    """The figure as an SVG for the phone: about as wide as the question card, text as text (the phone's font)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    with plt.rc_context({
        "svg.fonttype": "none", "font.size": 11, "axes.edgecolor": MUTED, "axes.labelcolor": INK, "text.color": INK,
        "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False, "axes.spines.right": False,
        "svg.hashsalt": "syllabyte",  # the same figure gives the same SVG
    }):
        # about the card's width on a phone (~310 pt), so 11 pt text stays 11 pt instead of being shrunk to fit
        fig, ax = plt.subplots(figsize=(3.6, 2.5 if f.kind == "chart" else 2.7))
        fig.patch.set_alpha(0)
        ax.patch.set_alpha(0)
        if f.kind == "chart":
            _draw_chart(ax, f)
        else:
            _draw_graph(ax, f)
        if f.title:
            ax.set_title(f.title, fontsize=12, color=INK)
        fig.tight_layout(pad=0.4)
        buf = io.StringIO()
        fig.savefig(buf, format="svg", transparent=True)
        plt.close(fig)
    return _clean_svg(buf.getvalue())


def _draw_chart(ax, f: QuestionFigure) -> None:
    lo, hi = _x_extent(f)
    bars = [s for s in f.series if s.kind == "bars"]
    width = 0.8 / max(1, len(bars))
    for i, s in enumerate(f.series):
        colour = COLOURS[i % len(COLOURS)]
        if s.expr:
            xs, ys = curve(s.expr, lo, hi)
            ax.plot(xs, [math.nan if y is None else y for y in ys], color=colour, lw=2, label=s.label)
        elif s.kind == "bars":
            k = bars.index(s)
            offset = (k - (len(bars) - 1) / 2) * width if len(bars) > 1 else 0.0
            span = min((b - a for a, b in zip(sorted(s.x), sorted(s.x)[1:])), default=1.0) or 1.0
            ax.bar([x + offset * span for x in s.x], s.y, width=width * span, color=colour, alpha=0.85, label=s.label)
        elif s.kind == "points":
            ax.scatter(s.x, s.y, s=22, color=colour, label=s.label, zorder=3)
        else:
            ax.plot(s.x, s.y, color=colour, lw=2, marker="o", ms=4, label=s.label)
    if f.categories:
        ax.set_xticks(range(len(f.categories)), f.categories)
    if f.x_range:
        ax.set_xlim(*f.x_range)
    if f.y_range:
        ax.set_ylim(*f.y_range)
    ax.set_xlabel(f.x_label or "")
    ax.set_ylabel(f.y_label or "")
    ax.grid(True, color="#e3e1ed", lw=0.8)
    ax.set_axisbelow(True)
    if any(s.label for s in f.series) and len(f.series) > 1:
        ax.legend(frameon=False, fontsize=10)


def _draw_graph(ax, f: QuestionFigure) -> None:
    import networkx as nx

    g = nx.DiGraph() if f.directed else nx.Graph()
    g.add_nodes_from(f.nodes)
    g.add_edges_from((e.source, e.target) for e in f.edges)
    pos = _tree_positions(f) if f.tree else _graph_positions(g.to_undirected())
    big = max(len(n) for n in f.nodes) > 2
    size = 760 if big else 520
    arrows = {"arrows": True, "arrowsize": 16} if f.directed else {"arrows": False}
    nx.draw_networkx_edges(g, pos, ax=ax, edge_color=MUTED, width=1.6, node_size=size, **arrows)
    nx.draw_networkx_nodes(g, pos, ax=ax, node_color="#ffffff", edgecolors=COLOURS[0], linewidths=1.8, node_size=size)
    nx.draw_networkx_labels(g, pos, ax=ax, font_size=12, font_color=INK)
    labels = {(e.source, e.target): e.label for e in f.edges if e.label}
    if labels:
        nx.draw_networkx_edge_labels(g, pos, edge_labels=labels, ax=ax, font_size=10, font_color=COLOURS[1], rotate=False,
                                     bbox={"boxstyle": "round,pad=0.15", "fc": "white", "ec": "none"})
    ax.set_axis_off()
    ax.margins(0.12)


__all__ = ["FigureEdge", "FigureSeries", "QuestionFigure", "curve", "drawn", "figure_problems", "figure_text", "render_figure"]
