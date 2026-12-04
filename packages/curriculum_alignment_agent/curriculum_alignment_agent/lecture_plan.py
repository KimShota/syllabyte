"""
A lecture planned as a whole (plan/lecture-objectives-plan.md L2, L3).

Extraction cuts units one at a time and leans small; nothing else looks at a lecture's units together. This step sees
the whole deck, the candidate units and the earlier lectures' units, and returns the lecture's final units: each one
learning objective, overlaps merged, narrow units folded in, every slide accounted for. It runs after `check_kus`
(so it plans from corrected units) and before `clean_deck_kus` (so ids and links are cleaned after merges).

Code checks the plan (`plan_problems`); problems ask the model once more, then the plan is kept with flags. A plan
that cannot be applied (a unit made from candidates that do not exist, two units with one id), or a failed call,
keeps the candidates as they were, flagged. A unit made from no candidate (an essential extraction missed) is checked
for the slides' slips like the candidates were.
"""

from __future__ import annotations

import re
import sys
from typing import Literal

from pydantic import BaseModel, Field
from syllabyte_common.llm import DEFAULT_MODEL, pdf_block, structured, text_block
from syllabyte_common.models import Exclusion, RunManifest, SlideDeck, SlideRef

from curriculum_alignment_agent.deck_kus import EarlierKu, UploadKU, _earlier_text
from curriculum_alignment_agent.ku_extractor import _deck_as_text

UnitType = Literal["concept", "application", "reasoning"]


class Essential(BaseModel):
    what: str = Field(description="a key concept, application or reasoning task of the lecture, in a few words")
    unit_type: UnitType
    slides: list[int]
    unit: str = Field(description="the id of the final unit whose objective or covers teaches it")


class PlannedUnit(BaseModel):
    id: str = Field(description="the unit's id; a candidate's id when the unit is that candidate, kept or grown")
    from_ids: list[str] = Field(description="the candidate ids it is made from, the main one first; [] for a new unit "
                                            "teaching an essential no candidate teaches")
    title: str
    short_title: str = Field(description="2 to 4 words for a phone screen")
    summary: str
    objective: str = Field(description='one sentence, "After this video you can ...", one main verb')
    unit_type: UnitType
    covers: list[str] = Field(description="the ideas, results and examples its video teaches, short phrases")
    supporting: list[str] = Field(description="ids of units it may recall in one line, not teach")
    excludes: list[Exclusion] = Field(description="what it leaves out because another unit teaches it")
    slides: list[int] = Field(description="this deck's slide numbers it draws from")
    visual_idea: str = Field(description="one sentence: how its video could picture it; the main candidate's when it "
                                         "still fits")


class LeftOutSlide(BaseModel):
    slide: int
    reason: str = Field(description="title, outline, admin, a repeat of an earlier lecture, ...")


class DroppedCandidate(BaseModel):
    candidate: str
    reason: str = Field(description="e.g. it repeats an earlier lecture's unit, which it names")


class Outcome(BaseModel):
    text: str = Field(description="the learning outcome, quoted word for word from the syllabus")
    units: list[str] = Field(description="the final units that teach it; empty when uncovered")
    uncovered: str = Field(description='why no unit teaches it although the slides touch it; "" when units teach it')


class LecturePlan(BaseModel):
    essentials: list[Essential]
    units: list[PlannedUnit]
    left_out: list[LeftOutSlide]
    dropped: list[DroppedCandidate]
    outcomes: list[Outcome]


PLAN_SYSTEM = """You plan one lecture's short videos for SyllaByte, which turns a professor's own slides into short (about 2 minute) educational videos. You get the syllabus, the lecture's slides, the units of earlier lectures, and candidate units another step extracted from this lecture one at a time. Candidates are often too many and too small: two teach the same thing from the same slides, an example or a lemma has a unit of its own, a unit repeats an earlier lecture.

Return the lecture's final units. Each is one learning objective with its own video; together they cover the lecture's essential concepts, applications and reasoning tasks.

First list the lecture's essentials from the slides themselves, slide by slide, before you look at the candidates: every definition, theorem, proposition, proof, algorithm, method and worked application the slides state or work through, each with its slides and the final unit that teaches it. Leave out only what is not taught (a passing remark, a reference, admin). The candidates miss things: an essential no candidate teaches gets a unit, a new one if no candidate is close (from_ids []), or folded into the unit it belongs with.

Then the units, by these rules:
- Each unit fits one video of about 2 minutes (at most about 150 seconds, 360 spoken words): its covers has at most 6 short entries, and its objective names what all of them serve. A unit whose covers holds things its objective does not need is two units.
- Separate algorithms, methods or results stay separate units, even when one builds on the other or the slides compare them: a comparison of two methods is its own reasoning unit, not where one method is taught.
- Merge two candidates that share an objective, or teach the same result from the same slides.
- Fold an example, a special case, a corollary, or a lemma used by one unit into the unit that uses it: an example goes in its covers; a lemma's statement goes in its covers or supporting, the lemma's own proof only if the lecture proves it.
- Keep separate a reasoning task with real content of its own (a proof the slides work through, a comparison of methods): a student who wants the result should not have to sit through the proof. An essential proof or derivation is always its own unit.
- Split a candidate that does not fit one video, or whose covers goes beyond its objective.
- Don't repeat earlier lectures: material an earlier lecture's unit teaches is a prerequisite or a supporting unit, not a unit, and there are no review units. A lecture that only reviews has no units. What the slides add to an old idea (a new condition, a new form) is new: it goes in the new unit that uses it.
- Cover the lecture: every essential is some unit's objective or in its covers.

Each unit:
- id: a candidate's id when it keeps one; a new id like "ku-clt-from-lln" otherwise. from_ids: the candidates it is made from, the main one first; [] only for a new unit teaching an essential no candidate teaches. Every candidate is in some unit's from_ids or in dropped, with a reason.
- objective: one sentence, "After this video you can ...", with one main verb (state, explain why, prove, compute, choose, trace). Two verbs joined by "and" are two objectives.
- unit_type: concept (what it is and why it holds), application (use it on a problem) or reasoning (a proof, comparing methods, finding the error).
- covers: what its video teaches, short phrases. supporting: ids of units (this lecture's final ids or earlier lectures' ids) it may recall in one line, not teach. excludes: what it leaves out because another unit teaches it, with that unit's id, e.g. {"what": "the MGF proof", "unit": "ku-clt-mgf-proof"}.
- title, short_title, summary and visual_idea: keep the candidates' wording where it still fits; a candidate's summary may hold a correction of the slides, so never bring back what the slides say instead.
- slides: the slides it draws from. Every slide of the deck is in some unit's slides or in left_out, with a reason.

Learning outcomes: the slides are the source. If the syllabus states learning outcomes, list the ones this lecture addresses, each quoted word for word, with the units that teach it; one the slides touch that no unit teaches gets units [] and a reason in uncovered. Never make a unit for an outcome the slides do not teach. Leave out outcomes that belong to other lectures: list an outcome only when these slides teach some of it, and mark it uncovered only when the slides start on it but no unit teaches it. No outcomes in the syllabus: outcomes is []."""


def _candidates_text(kus: list[UploadKU]) -> str:
    out = []
    for k in kus:
        slides = ", ".join(str(r.slide_number) for r in k.source_refs) or "none"
        lines = [f"id: {k.id}", f"title: {k.title}", f"summary: {k.summary}", f"slides: {slides}",
                 f"prerequisites: {', '.join(k.prerequisites) or 'none'}"]
        if k.objective:
            lines.append(f"objective: {k.objective}")
        if k.unit_type:
            lines.append(f"unit_type: {k.unit_type}")
        if k.covers:
            lines.append(f"covers: {'; '.join(k.covers)}")
        out.append("\n".join(lines))
    return "\n\n".join(out)


# --------------------------------------------------------------------------
# checks (no model calls)
# --------------------------------------------------------------------------

MAX_COVERS = 6

_VERBS = ("state", "explain", "prove", "compute", "choose", "trace", "apply", "use", "derive", "show", "compare",
          "find", "identify", "describe", "define", "calculate", "determine", "decide", "recognize", "recognise",
          "interpret", "estimate", "sketch", "write", "solve", "analyze", "analyse", "evaluate", "construct", "check",
          "verify", "implement", "run", "predict", "distinguish", "justify")
_SECOND_VERB = re.compile(r"\band\s+(" + "|".join(_VERBS) + r")\b", re.I)


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def structural_problems(plan: LecturePlan, candidates: list[UploadKU]) -> list[str]:
    """What stops the plan being applied at all."""
    cand = {k.id for k in candidates}
    problems: list[str] = []
    seen: set[str] = set()
    for u in plan.units:
        if u.id in seen:
            problems.append(f"two units have the id {u.id}")
        seen.add(u.id)
        unknown = [c for c in u.from_ids if c not in cand]
        if unknown:
            problems.append(f"unit {u.id}: from_ids names no candidate: {', '.join(unknown)}")
    return problems


def plan_problems(
    plan: LecturePlan, candidates: list[UploadKU], deck: SlideDeck, earlier_ids: set[str], syllabus_text: str,
) -> tuple[list[str], list[str]]:
    """(problems, flags). Problems are worth asking the model to fix: what can't be applied, a slide or candidate
    unaccounted for, a link to nothing, two units on the same slides. Flags are heuristics, kept with the plan: an
    objective that reads as two, a unit count outside the deck's band, an uncovered syllabus outcome."""
    problems = structural_problems(plan, candidates)
    flags: list[str] = []
    unit_ids = {u.id for u in plan.units}
    # a link may name a candidate a unit was made from: apply_plan points it at that unit
    known = unit_ids | earlier_ids | {c for u in plan.units for c in u.from_ids}

    cited = {n for u in plan.units for n in u.slides}
    left = {s.slide for s in plan.left_out}
    pages = [s.slide_number for s in deck.slides]
    missing = [n for n in pages if n not in cited and n not in left]
    if missing:
        problems.append(f"slides neither in a unit nor left out: {', '.join(map(str, missing))}")
    outside = sorted({n for n in cited | left if n not in pages})
    if outside:
        problems.append(f"slides that are not in this deck: {', '.join(map(str, outside))}")

    used = {c for u in plan.units for c in u.from_ids} | {d.candidate for d in plan.dropped}
    unused = [k.id for k in candidates if k.id not in used]
    if unused:
        problems.append(f"candidates in no unit's from_ids and not dropped: {', '.join(unused)}")

    for e in plan.essentials:
        if e.unit not in unit_ids:
            problems.append(f"essential '{e.what}' names unit {e.unit}, which is not a final unit")

    for u in plan.units:
        bad = [s for s in u.supporting if s == u.id or s not in known]
        if bad:
            problems.append(f"unit {u.id}: supporting names {', '.join(bad)} (itself or no unit of this or an earlier lecture)")
        bad = [x.unit for x in u.excludes if x.unit == u.id or x.unit not in known]
        if bad:
            problems.append(f"unit {u.id}: excludes names {', '.join(bad)} (itself or no unit of this or an earlier lecture)")

    by_slides: dict[tuple[int, ...], list[PlannedUnit]] = {}
    for u in plan.units:
        if u.slides:
            by_slides.setdefault(tuple(sorted(set(u.slides))), []).append(u)
    for slides, group in by_slides.items():
        # the same slides are fine for a result and its proof: one reasoning unit beside one that is not
        reasoning = [u for u in group if u.unit_type == "reasoning"]
        if len(group) > 1 and not (len(group) == 2 and len(reasoning) == 1):
            problems.append(f"units {', '.join(u.id for u in group)} have the same slides ({', '.join(map(str, slides))}): "
                            "merge them, or say what each teaches that the other does not")

    for u in plan.units:
        obj = u.objective.strip()
        if not obj:
            flags.append(f"unit {u.id} has no objective")
        elif len([s for s in re.split(r"(?<=[.!?])\s+", obj) if s]) > 1 or _SECOND_VERB.search(obj):
            flags.append(f"unit {u.id}: objective may be two objectives: {obj}")

    # one ~2 minute video teaches a handful of things; Stacks and QuickSort units that covered 8 (two algorithms, 15
    # slides) under a one-thing objective (runs/lecture-plan, 2026-12-03). Units per slide is no guide: CS decks spread
    # one idea over several build slides (0.15-0.27 units a slide), lecture notes pack several on one (0.9).
    for u in plan.units:
        if len([c for c in u.covers if c.strip()]) > MAX_COVERS:
            problems.append(f"unit {u.id} covers {len(u.covers)} things, more than one ~2 minute video teaches "
                            f"(at most {MAX_COVERS}): split it, or fold the minor ones into the main point")

    syllabus = _norm(syllabus_text)
    for o in plan.outcomes:
        if _norm(o.text) not in syllabus:
            problems.append(f"outcome not found word for word in the syllabus: {o.text}")
        bad = [x for x in o.units if x not in unit_ids]
        if bad:
            problems.append(f"outcome '{o.text}' names {', '.join(bad)}, which are not final units")
        if not o.units:
            flags.append(f"syllabus outcome not taught by any unit: {o.text}" + (f" ({o.uncovered})" if o.uncovered else ""))
    return problems, flags


# --------------------------------------------------------------------------
# applying a plan (no model calls)
# --------------------------------------------------------------------------

_BLOOM = ["remember", "understand", "apply", "analyze", "evaluate", "create"]
_LOAD = ["low", "medium", "high"]


def _new_unit(u: PlannedUnit) -> UploadKU:
    """The starting fields of a unit the plan made for an essential no candidate taught: medium on every scale. Its
    statement has not been checked for the slides' slips yet (new_unit_ids; extract_deck_kus checks it)."""
    return UploadKU(
        id=u.id, title=u.title, short_title=u.short_title, summary=u.summary, bloom_level="understand",
        cognitive_load="medium", visual_idea=u.visual_idea, short_worthiness=3,
        short_worthiness_reason="a unit the lecture plan added for an essential no extracted unit taught",
        kind="procedure" if u.unit_type == "application" else "concept",
    )


def new_unit_ids(record: dict) -> list[str]:
    """The units a plan made from no candidate."""
    return list(record.get("new_units", []))


def apply_plan(plan: LecturePlan, candidates: list[UploadKU], deck: SlideDeck, earlier_ids: set[str]) -> list[UploadKU]:
    """The final units. Each starts from its main candidate; a merged unit keeps the highest Bloom level, load,
    difficulty and worthiness of its candidates, all their corrections, and their prerequisites. Links to a candidate
    that was merged away point to the unit that took it. A unit made from no candidate starts from `_new_unit`. Ids
    are made unique later, by clean_deck_kus."""
    by_id = {k.id: k for k in candidates}
    final = {u.id for u in plan.units}
    owner: dict[str, str] = {}
    for u in plan.units:
        for c in u.from_ids:
            owner.setdefault(c, u.id)

    def to_final(ref: str) -> str | None:
        if ref in final:
            return ref
        if ref in owner:
            return owner[ref]
        return ref if ref in earlier_ids else None

    def remap(refs: list[str], self_id: str) -> list[str]:
        out: list[str] = []
        for r in refs:
            t = to_final(r)
            if t and t != self_id and t not in out:
                out.append(t)
        return out

    out: list[UploadKU] = []
    for u in plan.units:
        srcs = [by_id[c] for c in u.from_ids] or [_new_unit(u)]
        base = srcs[0]
        corrections = list(dict.fromkeys(s.correction.strip() for s in srcs if s.correction.strip()))
        kind = base.kind or ("procedure" if u.unit_type == "application" else "concept")
        out.append(base.model_copy(update={
            "id": u.id,
            "title": u.title.strip() or base.title,
            "short_title": u.short_title.strip() or base.short_title,
            "summary": u.summary.strip() or base.summary,
            "visual_idea": u.visual_idea.strip() or base.visual_idea,
            "objective": u.objective.strip(),
            "unit_type": u.unit_type,
            "kind": kind,
            "covers": [c.strip() for c in u.covers if c.strip()],
            "supporting": remap(u.supporting, u.id),
            "excludes": [x.model_copy(update={"unit": t}) for x in u.excludes if (t := to_final(x.unit)) and t != u.id],
            "prerequisites": remap([p for s in srcs for p in s.prerequisites], u.id),
            "source_refs": [SlideRef(deck_name=deck.name, slide_number=n) for n in dict.fromkeys(u.slides)],
            "bloom_level": max((s.bloom_level for s in srcs), key=_BLOOM.index),
            "cognitive_load": max((s.cognitive_load for s in srcs), key=_LOAD.index),
            "difficulty": max(s.difficulty for s in srcs),
            "short_worthiness": max(s.short_worthiness for s in srcs),
            "correction": " ".join(corrections),
            "misconception": next((s.misconception for s in srcs if s.misconception), base.misconception),
            "alternative": next((s.alternative for s in srcs if s.alternative), base.alternative),
        }))
    return out


# --------------------------------------------------------------------------
# the model call
# --------------------------------------------------------------------------


def plan_lecture(
    candidates: list[UploadKU],
    deck: SlideDeck,
    *,
    course_name: str,
    syllabus_text: str,
    lecture_n: int,
    lecture_title: str,
    earlier: list[EarlierKu],
    model: str = DEFAULT_MODEL,
    manifest: RunManifest | None = None,
) -> tuple[list[UploadKU], dict]:
    """The lecture's final units, and the plan's record (essentials, merges, slides left out, outcomes, flags).
    With no candidates there is nothing to plan."""
    if not candidates:
        return candidates, {"applied": False, "flags": []}
    earlier_ids = {k.id for k in earlier}
    context = (
        f"Course: {course_name}\n\n=== SYLLABUS ===\n{syllabus_text}\n\n"
        f"=== KNOWLEDGE UNITS OF EARLIER LECTURES ===\n{_earlier_text(earlier)}\n\n"
        f"=== DECK '{deck.name}': lecture {lecture_n}, {lecture_title} ===\n"
        f"Its slides are numbered {', '.join(str(s.slide_number) for s in deck.slides)}.\n\n"
        f"=== CANDIDATE UNITS ===\n{_candidates_text(candidates)}\n\nPlan the lecture's units now."
    )
    if deck.has_images and deck.source_path.lower().endswith(".pdf"):
        base = [pdf_block(deck.source_path)]
    else:
        base = [text_block(_deck_as_text(deck))]

    plan: LecturePlan | None = None
    problems: list[str] = []
    flags: list[str] = []
    for attempt in range(2):
        ask = context if attempt == 0 else (
            context + "\n\n=== YOUR LAST PLAN HAD THESE PROBLEMS; RETURN THE WHOLE PLAN WITH THEM FIXED ===\n"
            + "\n".join(f"- {p}" for p in problems))
        try:
            got = structured(schema=LecturePlan, content=[*base, text_block(ask)], system=PLAN_SYSTEM,
                             stage="plan_lecture", model=model, max_tokens=32000, manifest=manifest)
        except Exception as e:  # noqa: BLE001 — the candidates stay as they were
            print(f"[lecture_plan] plan call failed ({type(e).__name__}: {e}); keeping the extracted units", file=sys.stderr)
            break
        got_problems, got_flags = plan_problems(got, candidates, deck, earlier_ids, syllabus_text)
        # keep the better of the two answers: one that can be applied, then fewer problems
        def score(p: LecturePlan, n: int) -> tuple[bool, int]:
            return bool(structural_problems(p, candidates)), n
        if plan is None or score(got, len(got_problems)) <= score(plan, len(problems)):
            plan, problems, flags = got, got_problems, got_flags
        if not problems:
            break

    if plan is None or structural_problems(plan, candidates):
        why = "the plan call failed" if plan is None else "; ".join(structural_problems(plan, candidates))
        return candidates, {"applied": False, "flags": [f"lecture plan not applied, extracted units kept: {why}"]}

    units = apply_plan(plan, candidates, deck, earlier_ids)
    record = {
        "applied": True,
        "candidates": len(candidates),
        "units": len(units),
        "merges": [{"unit": u.id, "from": u.from_ids} for u in plan.units if u.from_ids and u.from_ids != [u.id]],
        "new_units": [u.id for u in plan.units if not u.from_ids],
        "essentials": [e.model_dump() for e in plan.essentials],
        "left_out": [s.model_dump() for s in plan.left_out],
        "dropped": [d.model_dump() for d in plan.dropped],
        "outcomes": [o.model_dump() for o in plan.outcomes],
        "flags": problems + flags,
    }
    return units, record
