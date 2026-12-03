"""
The per-KU item bank (plan/per-ku-profiling-plan.md D4, D5).

Every Knowledge Unit gets three multiple-choice items, one per Bloom tier, written by an LLM from that KU's slides:

    basic     Remember / Understand   restate or recognise the idea
    applied   Apply / Analyze         use it on a small new case, or take a situation apart
    advanced  Evaluate / Create       judge a claim or design, spot the flaw, predict a change

The proposal (§3.2) maps readiness to those tiers, and `readiness_level` reads a KU's level off the difficulties
of its own applied and advanced items. This module is the LLM-free part: how an item's difficulty (beta) is set,
how the three items are put in order, how a generated KU becomes `Item`s, and what a valid bank looks like. The
script scripts/build_item_bank.py does the generation, caching and file output around it.

Difficulty before calibration (D5): the LLM rates the KU once (how hard the concept is for a student meeting it
for the first time), and beta = tier offset + LLM_KU_DIFFICULTY_WEIGHT x that rating. A hard KU shifts all three
of its items up and the tier spreads them one logit apart. The LLM is not asked to score the three items
separately: it already calls a basic item easy, so a per-item score would count the tier twice, and per-item
scores are the noisiest signal available. The three betas are still forced into strictly increasing order, a
guard for when the offsets are tuned. Discrimination stays 1.0 until post-pilot calibration.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence

from pydantic import BaseModel, ConfigDict, Field
from syllabyte_common.learner import Item, ItemTier
from syllabyte_common.models import SlideRef

from assessment_agent.question_figure import QuestionFigure, drawn, figure_problems, figure_text, render_figure

TIERS: tuple[ItemTier, ...] = ("basic", "applied", "advanced")
TIER_BLOOM: dict[ItemTier, str] = {
    "basic": "Remember / Understand",
    "applied": "Apply / Analyze",
    "advanced": "Evaluate / Create",
}

# Design choices, listed in the plan's traceability table; recalibrate from pilot data.
TIER_BETA_OFFSET: dict[ItemTier, float] = {"basic": -1.0, "applied": 0.0, "advanced": 1.0}
LLM_KU_DIFFICULTY_WEIGHT = 0.5  # the LLM rates the KU on -2..2, so it moves its items by at most +-1 logit
LLM_KU_DIFFICULTY_RANGE = (-2.0, 2.0)
MIN_TIER_GAP = 0.2  # beta(applied) >= beta(basic) + gap, and the same for advanced


class BankMCQ(BaseModel):
    """One written question. No difficulty here: it is set per KU and tier, not per item (see the module doc)."""

    stem: str
    options: list[str] = Field(min_length=3, max_length=3)
    correct_index: int = Field(ge=0, le=2)
    explanation: str  # one or two sentences, shown after the answer
    hint: str | None = None  # a nudge that does not give the answer away
    # the graph, chart or network the question asks the student to read; kind "none" when it has none (question_figure.py).
    # Required in the schema and never null, which keeps the three-question response under the API's schema limits.
    figure: QuestionFigure = Field(default_factory=QuestionFigure)

    model_config = ConfigDict(json_schema_extra=lambda s: s.setdefault("required", []).append("figure"))


class KuBankGen(BaseModel):
    """What the LLM writes for one KU: three items, the slides that ground them, and a difficulty rating."""

    basic: BankMCQ
    applied: BankMCQ
    advanced: BankMCQ
    slides: list[int]
    ku_difficulty: float = Field(ge=-3, le=3)  # -2 (very easy) .. 2 (hard) for a first-time learner; 0 is medium


def tier_beta(tier: ItemTier, ku_difficulty: float) -> float:
    lo, hi = LLM_KU_DIFFICULTY_RANGE
    return TIER_BETA_OFFSET[tier] + LLM_KU_DIFFICULTY_WEIGHT * min(max(ku_difficulty, lo), hi)


def order_tiers(betas: Mapping[ItemTier, float]) -> dict[ItemTier, float]:
    """Force basic < applied < advanced with at least MIN_TIER_GAP between neighbours, moving only upward.

    If the LLM called the advanced item easier than the applied one, the readiness rule (theta >= b) would
    otherwise make "proficient without developing" possible; ordering the tiers closes that.
    """
    out = dict(betas)
    out["applied"] = max(out["applied"], out["basic"] + MIN_TIER_GAP)
    out["advanced"] = max(out["advanced"], out["applied"] + MIN_TIER_GAP)
    return {t: round(out[t], 4) for t in TIERS}


def tier_difficulties(ku_difficulty: float) -> dict[ItemTier, float]:
    """A KU's question difficulty at each tier, ordered: the betas its bank items get, and what an uploaded KU carries
    before any question on it is written (plan/slide-uploads-plan.md V4)."""
    return order_tiers({t: tier_beta(t, ku_difficulty) for t in TIERS})


# Words of prose a student reads on a phone, a formula counting as one word and a fenced code/data block not at all
# (it has its own limit). 90 until 2026-12-03, when pilot students found the questions too long; a figure now carries
# what a long setup used to describe.
MAX_STEM_WORDS = 40
MAX_OPTION_WORDS = 12
MAX_BLOCK_LINES = 8
# Slide-dependent wording is never self-contained. Whether a graph/table/example is
# fully described in the question is checked by the reviewer, not a keyword blacklist.
_UNSEEN_MATERIAL = re.compile(r"\b(?:the|this|that|these)\s+(?:[\w-]+\s+){0,2}?slides?\b", re.IGNORECASE)

# a sentence that ends cleanly: one full stop, question mark or exclamation mark, then at most a closing quote or bracket
_CLEAN_END = re.compile(r"[^.?!][.?!][\"'”’)\]]?$")

# LaTeX maths as the app reads it (packages/core/src/questionContent.ts): code first, then $$…$$, then $…$ on one
# line, opened by a non-space and closed by a non-space that no digit follows. \$ is a literal dollar.
_CODE = re.compile(r"```[\s\S]*?(?:```|$)|`[^`\r\n]+`")
_MATH = re.compile(r"\$\$([\s\S]+?)\$\$|\$(?=\S)((?:\\.|[^$\\\r\n])+?)(?<=\S)\$(?!\d)")
_COMMAND = re.compile(r"\\[A-Za-z]+")
# a $ that looks like it opens maths (a letter, backslash or brace after it) but never closes
_OPEN_DOLLAR = re.compile(r"\$(?=[A-Za-z\\{(])")


def latex_problems(text: str) -> list[str]:
    """Maths the app would show as raw LaTeX: commands outside dollar signs, a dollar sign that never closes, or
    unbalanced braces inside one formula."""
    out = []
    prose = _CODE.sub(" ", text).replace("\\$", " ")
    formulas = [a or b for a, b in _MATH.findall(prose)]
    outside = _MATH.sub(" ", prose)
    if cmds := sorted(set(_COMMAND.findall(outside))):
        out.append(f"LaTeX outside dollar signs ({', '.join(cmds)}); put every formula between $ signs")
    elif _OPEN_DOLLAR.search(outside):
        out.append("a $ that opens a formula but never closes; end every formula with $ (a literal dollar sign is \\$)")
    for f in formulas:
        depth = 0
        for c in re.sub(r"\\.", "", f):
            depth += {"{": 1, "}": -1}.get(c, 0)
            if depth < 0:
                break
        if depth:
            out.append(f"unbalanced braces in ${f}$")
    return out


_FENCED = re.compile(r"```[^\n]*\n([\s\S]*?)```")


def prose_words(text: str) -> int:
    """The words a student reads: a formula counts as one, a fenced block as none."""
    prose = _CODE.sub(" ", _FENCED.sub(" ", text)).replace("\\$", " ")
    return sum(1 for w in _MATH.sub(" F ", prose).split() if re.search(r"\w", w))  # "$b$," is one word, not two


def mcq_problems(m: BankMCQ) -> list[str]:
    """What the code can see is wrong with a pre-check question, worded as instructions for the rewrite. The student
    takes the check before the lecture, on a phone, so the question must stand on its own, be short, and not give
    its answer away by its length."""
    out = []
    if not m.stem.strip().endswith("?"):
        # the model likes to end an advanced stem on a claim with no question, so the student has to guess the task
        out.append("the stem must end with a question that tells the student what to do")
    prose = re.sub(r"```[^\n]*\n[\s\S]*?```", "", m.stem)
    if (n := prose_words(m.stem)) > MAX_STEM_WORDS:
        out.append(f"the stem has {n} words; keep it to {MAX_STEM_WORDS} or fewer (a figure can show what the words describe)")
    if long := [f"option {'ABC'[i]} ({n} words)" for i, o in enumerate(m.options) if (n := prose_words(o)) > MAX_OPTION_WORDS]:
        out.append(f"keep each option to {MAX_OPTION_WORDS} words or fewer: {', '.join(long)}")
    if any(len(b.strip("\n").splitlines()) > MAX_BLOCK_LINES for b in _FENCED.findall(m.stem)):
        out.append(f"a code or data block in the stem is at most {MAX_BLOCK_LINES} lines")
    out += figure_problems(m.figure)
    refs = sorted({hit.group(0) for text in (prose, *m.options) for hit in _UNSEEN_MATERIAL.finditer(text)})
    if refs:
        out.append(
            f"the question points at material the student has not seen ({', '.join(repr(r) for r in refs)}); "
            "describe the case in the stem instead"
        )
    # Length balance and absolute words are semantic review concerns. Formula lengths differ
    # naturally, and quantifiers/negations are often exactly what a logic question tests.
    for name, text in (("explanation", m.explanation), ("hint", m.hint)):
        if text is not None and not _CLEAN_END.search(text.strip()):
            out.append(f"the {name} must be complete sentences ending in one full stop or question mark, with nothing after it")
    parts = [("the stem", m.stem), *((f"option {'ABC'[i]}", o) for i, o in enumerate(m.options)),
             ("the explanation", m.explanation), ("the hint", m.hint)]
    out += [f"{name} has {p}" for name, text in parts if text for p in latex_problems(text)]
    return out


def stem_problems(gen: KuBankGen) -> list[str]:
    """`mcq_problems` for each of the KU's three questions, prefixed by its tier."""
    return [f"{t}: {p}" for t in TIERS for p in mcq_problems(getattr(gen, t))]


def bank_item_id(ku_id: str, tier: ItemTier) -> str:
    return f"as-{ku_id}-{tier}"


def lecture_topic_id(lecture_n: int) -> str:
    """A topic is a lecture (plan D2)."""
    return f"lecture-{lecture_n}"


def assemble_ku_items(ku_id: str, topic_id: str, gen: KuBankGen, deck_name: str = "slides") -> list[Item]:
    """The KU's three bank items, difficulty set and ordered, answers not yet balanced. `deck_name`: the deck the
    slide numbers refer to (the dev course has one, "slides")."""
    betas = tier_difficulties(gen.ku_difficulty)
    refs = [SlideRef(deck_name=deck_name, slide_number=n) for n in gen.slides]
    items = []
    for t in TIERS:
        m: BankMCQ = getattr(gen, t)
        items.append(
            Item(
                id=bank_item_id(ku_id, t), ku_id=ku_id, topic_id=topic_id, context="assessment", stem=m.stem,
                options=list(m.options), correct_index=m.correct_index, allows_not_sure=True, explanation=m.explanation,
                hint=m.hint, difficulty_prior=betas[t], discrimination=1.0, tier=t, source_refs=refs, **figure_fields(m),
            )
        )
    return items


def figure_fields(m: BankMCQ) -> dict:
    """An Item's figure: the SVG the phone draws and the same figure in words, for a screen reader."""
    if drawn(m.figure) is None:
        return {}
    return {"figure_svg": render_figure(m.figure), "figure_alt": figure_text(m.figure)}


def balance_positions(items: Iterable[Item], ku_order: Sequence[str]) -> None:
    """Spread the keyed answer evenly over A/B/C (the model favours some slots).

    The target slot is (KU position in the whole course + tier position) mod 3, so it does not depend on which
    KUs a run happens to include, and over a full bank each slot is keyed equally often (+-1). Options are swapped
    in place; nothing in an explanation or hint refers to option positions.
    """
    rank = {k: i for i, k in enumerate(sorted(ku_order))}
    for it in items:
        assert it.ku_id is not None and it.tier is not None
        target = (rank[it.ku_id] + TIERS.index(it.tier)) % 3
        c = it.correct_index
        if c != target:
            it.options[c], it.options[target] = it.options[target], it.options[c]
            it.correct_index = target


def validate_bank(items: Sequence[Item], ku_ids: Iterable[str]) -> list[str]:
    """Problems that would make the bank unusable for CAT; an empty list means it is fine."""
    ku_ids = list(ku_ids)
    problems: list[str] = []
    ids = [i.id for i in items]
    if len(set(ids)) != len(ids):
        problems.append("duplicate item ids")
    by_ku: dict[str, dict[str, Item]] = {}
    for it in items:
        if it.context != "assessment" or it.tier is None or it.ku_id is None:
            problems.append(f"{it.id}: not a bank item (needs context 'assessment', a tier and a KU)")
            continue
        if it.tier in by_ku.setdefault(it.ku_id, {}):
            problems.append(f"{it.ku_id}: two {it.tier} items")
        by_ku[it.ku_id][it.tier] = it
        if len(it.options) != 3:
            problems.append(f"{it.id}: needs exactly 3 options")
        if it.discrimination != 1.0:
            problems.append(f"{it.id}: discrimination must be 1.0 until calibration")
    for ku in ku_ids:
        have = by_ku.get(ku, {})
        missing = [t for t in TIERS if t not in have]
        if missing:
            problems.append(f"{ku}: missing {', '.join(missing)}")
            continue
        b = [have[t].difficulty_prior for t in TIERS]
        if not (b[0] + MIN_TIER_GAP - 1e-9 <= b[1] and b[1] + MIN_TIER_GAP - 1e-9 <= b[2]):
            problems.append(f"{ku}: difficulties not in tier order ({b})")
    unknown = set(by_ku) - set(ku_ids)
    if unknown:
        problems.append(f"items for unknown KUs: {sorted(unknown)}")
    return problems

