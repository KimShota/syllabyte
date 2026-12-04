"""
Knowledge Units for one uploaded deck (plan/slide-uploads-plan.md U3, U7).

A deck is processed once, in lecture order, with the syllabus and the KUs of the earlier lectures, so a KU may build
on an earlier lecture's KU. When an earlier lecture's deck arrives after later ones (U7), `find_links` adds the links
from the later lectures' KUs back to it; it never changes a KU.
"""

from __future__ import annotations

import re
import sys

from pydantic import BaseModel, Field
from syllabyte_common.llm import DEFAULT_MODEL, pdf_block, structured, text_block
from syllabyte_common.models import KnowledgeUnit, RunManifest, SlideDeck

from curriculum_alignment_agent.ku_extractor import (
    LEGACY_SYSTEM_PROMPT, SYSTEM_PROMPT, _deck_as_text, lecture_plan_on,
)


class UploadKU(KnowledgeUnit):
    short_title: str = Field(description="2 to 4 words for a phone screen, e.g. 'Potential outcomes'")
    # how hard the concept is for a first-time learner, -2..2: sets its questions' difficulty before any is written
    # (plan/slide-uploads-plan.md V4; the bank asked for it as ku_difficulty)
    difficulty: float = Field(default=0.0, ge=-3, le=3)


class UploadKUList(BaseModel):
    knowledge_units: list[UploadKU]


class EarlierKu(BaseModel):
    """A KU already in the course, as context for a later deck or the link pass."""

    id: str
    title: str
    summary: str
    lecture_n: int


_SAME_DECK_RULE = """  - Lists prerequisites as OTHER Knowledge Unit ids from this same deck, \
if any (use ids you invent consistently, e.g. "ku-big-o-definition")."""
assert _SAME_DECK_RULE in SYSTEM_PROMPT, "ku_extractor.SYSTEM_PROMPT changed; update the prerequisite rule here"
assert _SAME_DECK_RULE in LEGACY_SYSTEM_PROMPT, "ku_extractor.LEGACY_SYSTEM_PROMPT changed; update the rule here"
_UPLOAD_RULE = (
    """  - Lists prerequisites: ids of OTHER Knowledge Units it directly builds on, either from this deck (ids you \
invent consistently, e.g. "ku-big-o-definition") or from the earlier lectures' units listed in the request (use \
their ids exactly). Only direct prerequisites a student must know first, not everything related.
  - Has a short_title of 2 to 4 words for a phone screen.
  - Has a difficulty from -2 (very easy) to 2 (hard): how hard this CONCEPT is for a student meeting it for the first \
time; 0 is medium.
  - Is true. Lecture notes have slips, handwritten ones most: a false general claim, a missing condition or \
hypothesis, an index off by one, a conclusion drawn from less than it needs, a construction that does not give what \
is claimed of it. Check every statement you take from the slides as a mathematician would (try simple examples \
and edge cases; ask whether a known theorem contradicts it). Where one is false, write the title and \
summary with the standard correct statement, in the slides' own notation and at their level, without mentioning \
the slip, and put in `correction` what the slides say and what holds instead, in one to three sentences. Leave \
`correction` empty when the slides are right: a loose or informal statement is not a slip, and a choice of \
convention is not one either."""
)
UPLOAD_SYSTEM = SYSTEM_PROMPT.replace(_SAME_DECK_RULE, _UPLOAD_RULE)
LEGACY_UPLOAD_SYSTEM = LEGACY_SYSTEM_PROMPT.replace(_SAME_DECK_RULE, _UPLOAD_RULE)


def _earlier_text(earlier: list[EarlierKu]) -> str:
    if not earlier:
        return "(none: this is the first lecture with slides)"
    return "\n".join(f"- {k.id} (lecture {k.lecture_n}): {k.title}. {k.summary}" for k in earlier)


def extract_deck_kus(
    *,
    course_name: str,
    syllabus_text: str,
    lecture_n: int,
    lecture_title: str,
    deck: SlideDeck,
    earlier: list[EarlierKu],
    taken_ids: set[str],
    model: str = DEFAULT_MODEL,
    manifest: RunManifest | None = None,
    plan_record: dict | None = None,
) -> list[UploadKU]:
    """The deck's KUs, with ids unique in the course and prerequisites only to this deck or earlier lectures. The
    candidates are checked for slips, then planned as a lecture (lecture_plan.py); `plan_record`, when given, gets
    the plan's record (merges, slides left out, syllabus outcomes, flags)."""
    from curriculum_alignment_agent.lecture_plan import new_unit_ids, plan_lecture  # it imports this module
    context = (
        f"Course: {course_name}\n\n=== SYLLABUS ===\n{syllabus_text}\n\n"
        f"=== KNOWLEDGE UNITS OF EARLIER LECTURES ===\n{_earlier_text(earlier)}\n\n"
        f"=== DECK '{deck.name}': lecture {lecture_n}, {lecture_title} ===\n"
        f"Extract Knowledge Units from this deck, citing deck_name='{deck.name}' in every source_refs entry."
    )
    if deck.has_images and deck.source_path.lower().endswith(".pdf"):
        content = [pdf_block(deck.source_path), text_block(context)]
    else:
        content = [text_block(context + "\n\n" + _deck_as_text(deck))]
    planned = lecture_plan_on()  # SYLLABYTE_LECTURE_PLAN=off: the extraction as it was, no lecture plan
    upload_system = UPLOAD_SYSTEM if planned else LEGACY_UPLOAD_SYSTEM
    out = structured(
        schema=UploadKUList, content=content, system=upload_system, stage="extract_kus", model=model,
        max_tokens=32000, manifest=manifest,
    )
    if why := degenerate(out.knowledge_units, deck):
        # once in ten QuickSort runs the call returned one unit with no slides (runs/lecture-plan, 2026-12-03)
        print(f"[extract_kus] {deck.name}: {why}; asking once more", file=sys.stderr, flush=True)
        again = structured(
            schema=UploadKUList, content=content, system=upload_system, stage="extract_kus_retry", model=model,
            max_tokens=32000, manifest=manifest,
        )
        if not degenerate(again.knowledge_units, deck) or len(again.knowledge_units) > len(out.knowledge_units):
            out = again
    kus = check_kus(out.knowledge_units, deck, manifest=manifest)
    if planned:
        kus, record = plan_lecture(
            kus, deck, course_name=course_name, syllabus_text=syllabus_text, lecture_n=lecture_n,
            lecture_title=lecture_title, earlier=earlier, model=model, manifest=manifest,
        )
    else:
        record = {"applied": False, "off": True, "flags": []}
    # a unit the plan added for an essential no candidate taught has not been checked for the slides' slips
    if new := set(new_unit_ids(record)):
        checked = {k.id: k for k in check_kus([k for k in kus if k.id in new], deck, manifest=manifest)}
        kus = [checked.get(k.id, k) for k in kus]
    if plan_record is not None:
        plan_record.update(record)
    return clean_deck_kus(kus, deck, {k.id for k in earlier}, taken_ids)


def degenerate(kus: list[UploadKU], deck: SlideDeck) -> str:
    """Why an extraction answer is not usable as it stands ("" when it is): a unit citing no slide breaks the grounding
    contract, and fewer than one unit per 15 slides means the answer stopped early."""
    if any(not k.source_refs for k in kus):
        return "a unit cites no slide"
    if len(kus) * 15 < len(deck.slides):
        return f"{len(kus)} units for {len(deck.slides)} slides"
    return ""


class KuCheck(BaseModel):
    id: str
    attempt: str = Field(description="your strongest attempt to refute it, in one or two sentences")
    holds: bool
    title: str = Field(description='the corrected title; "" when it holds')
    summary: str = Field(description='the corrected summary; "" when it holds')
    visual_idea: str = Field(description='the visual idea for the corrected statement; "" when it holds')
    correction: str = Field(description='what the slides say that is false and what holds instead, 1-3 sentences; "" when it holds')


class KuChecks(BaseModel):
    checks: list[KuCheck]


CHECK_SYSTEM = """You are a careful professor checking another professor's lecture notes before students learn from them. You get the notes and the Knowledge Units taken from them. The notes have slips, handwritten ones most, and the units repeat some of them.

Take each unit on its own and try to refute every claim its summary makes, and the claim of its slides it rests on:
- Look for a counterexample: the simplest cases, extreme and degenerate ones, the standard examples of the subject.
- Ask whether a theorem the subject has (also one the course has not reached) contradicts it: a set, function or algorithm with all the listed properties may not exist.
- Recompute every number, index, sum and bound.
- Where the slides construct something, work out what the construction as drawn and written really gives, and compare it with what is claimed of it.
- Check that each conclusion follows from what is given: no missing hypothesis, right direction, right quantifier.
- Check it against the deck's other units: two that can't both be true mean one is false.

Set holds=false only for a real falsehood a student would learn wrongly: not for an informal or incomplete statement, a convention, or a difference of taste. Then rewrite the title and summary so that they are true, changing as little as possible, in the notes' notation and at their level, without mentioning the slip (students read them), and say in `correction` what is false and what holds instead. If the unit holds but its slides contain a slip it already avoids, keep holds=true and say so in `correction`.
Return one check per unit, in order."""


# Once a deck, about $0.30 and 80 s. On the Analysis 2 chapter (2026-11-25) Sonnet found 2 of 3 false units for $0.13;
# Opus found all 3, the third a construction whose limit isn't the function the notes say it is.
CHECK_MODEL = "claude-opus-5-5"


def check_kus(kus: list[UploadKU], deck: SlideDeck, *, model: str = CHECK_MODEL, manifest: RunManifest | None = None) -> list[UploadKU]:
    """The units with false statements corrected. A separate call that only tries to refute: the extractor, asked to
    check as it went, corrected 2 of the 4 slips its Analysis 2 units repeated (2026-11-25). If it fails, the units
    stay as they were."""
    if not kus:
        return kus
    listing = "\n\n".join(
        f"id: {k.id}\ntitle: {k.title}\nsummary: {k.summary}\nvisual_idea: {k.visual_idea}\nslides: "
        + ", ".join(str(r.slide_number) for r in k.source_refs)
        + (f"\nalready corrected: {k.correction}" if k.correction.strip() else "") for k in kus)
    text = text_block(f"=== KNOWLEDGE UNITS ===\n{listing}\n\nCheck every unit now.")
    notes = (pdf_block(deck.source_path) if deck.has_images and deck.source_path.lower().endswith(".pdf")
             else text_block(_deck_as_text(deck)))
    try:
        out = structured(schema=KuChecks, content=[notes, text], system=CHECK_SYSTEM, stage="check_kus", model=model,
                         max_tokens=32000, effort="high", manifest=manifest)
        checks = {c.id: c for c in out.checks}
    except Exception as e:
        print(f"[check_kus] {deck.name}: the check failed, the units stay as they are: {e}", file=sys.stderr, flush=True)
        return kus
    done = []
    for k in kus:
        c = checks.get(k.id)
        if c is None:
            done.append(k)
            continue
        new = {"correction": c.correction.strip() or k.correction.strip()}  # the check saw the extractor's
        if not c.holds and c.summary.strip():
            new |= {f: v for f in ("title", "summary", "visual_idea") if (v := getattr(c, f).strip())}
            print(f"[check_kus] {k.id}: corrected: {c.correction[:300]}", file=sys.stderr, flush=True)
        done.append(k.model_copy(update=new))
    return done


class KuTeaser(BaseModel):
    id: str
    teaser: str = Field(description="one plain sentence, at most 15 words: what question or idea the topic is about")


class KuTeasers(BaseModel):
    teasers: list[KuTeaser]


TEASER_SYSTEM = """You write the one-line blurbs a student reads about a lecture's topics while waiting to take a short quiz on them. The quiz finds out what the student already knows, so a blurb must not teach: it says what a topic is ABOUT, never what it SAYS.

For each topic write one plain sentence of at most 15 words that names the question it answers or the idea it is about, in everyday words a student who has not seen it yet understands. For example, for Markov's inequality: "How much knowing only the average tells you about the chance of a very large value."

A blurb must not contain: a formula, symbol, number or variable name; the topic's result, rule, definition or answer, even in words ("the chance is at most the mean divided by a"); a worked example or its outcome; which option is right in a comparison; or a hint that would help answer a question on it. Asking the question ("When does ...?", "How ...?") is fine; answering it is not.
Return one blurb per topic, with its id, in order."""

# a blurb with one of these is a formula or a result, so it is not shown; one that states a result in words gets past
# this and only the prompt stops it
_TEASER_LEAK = re.compile(r"[0-9=<>≤≥≠≈±√∑∏∫^$\\|∈∉⊂⊆∀∃→⇒/\[\]{}_²³·×÷∞]")
TEASER_MAX_CHARS = 140


def write_teasers(kus: list[EarlierKu | UploadKU], *, model: str = DEFAULT_MODEL, manifest: RunManifest | None = None) -> dict[str, str]:
    """A one-line blurb per KU, by id, for the lecture page while its check's questions are written (pilot feedback
    2026-12): what the topic is about, never its content, since the check that follows measures what the student
    already knows. A blurb that fails the leak screen, and every one when the call fails, is left out: the page then
    shows the title alone."""
    if not kus:
        return {}
    listing = "\n\n".join(f"id: {k.id}\ntitle: {k.title}\nwhat it teaches (do not reveal): {k.summary}" for k in kus)
    try:
        out = structured(schema=KuTeasers, content=[text_block(f"=== TOPICS ===\n{listing}\n\nWrite the blurbs now.")],
                         system=TEASER_SYSTEM, stage="write_teasers", model=model, max_tokens=4000, manifest=manifest)
    except Exception as e:
        print(f"[write_teasers] the call failed, no blurbs: {e}", file=sys.stderr, flush=True)
        return {}
    ids = {k.id for k in kus}
    kept: dict[str, str] = {}
    for t in out.teasers:
        text = " ".join(t.teaser.split())
        if t.id not in ids or not text or len(text) > TEASER_MAX_CHARS or _TEASER_LEAK.search(text):
            print(f"[write_teasers] {t.id}: left out: {text[:200]!r}", file=sys.stderr, flush=True)
            continue
        kept[t.id] = text
    return kept


def clean_deck_kus(kus: list[UploadKU], deck: SlideDeck, earlier_ids: set[str], taken_ids: set[str]) -> list[UploadKU]:
    """Makes the model's output safe to store: ids unique in the course (a clash gets a suffix), prerequisites,
    supporting and excluded units only to this deck's KUs or earlier lectures' (an id of this deck wins over an earlier
    one with the same name), no cycles, and slide references to this deck's pages only."""
    used = set(taken_ids)
    new_ids: list[str] = []
    first: dict[str, str] = {}  # the model's id -> the stored id of the first KU that had it
    for k in kus:
        new, n = k.id, 2
        while new in used:
            new, n = f"{k.id}-{n}", n + 1
        used.add(new)
        new_ids.append(new)
        first.setdefault(k.id, new)
    pages = {s.slide_number for s in deck.slides}

    def links(ids: list[str], kid: str) -> list[str]:
        kept: list[str] = []
        for p in ids:
            target = first.get(p) or (p if p in earlier_ids else None)
            if target and target != kid and target not in kept:
                kept.append(target)
        return kept

    out: list[UploadKU] = []
    for k, kid in zip(kus, new_ids):
        refs = [r.model_copy(update={"deck_name": deck.name}) for r in k.source_refs if r.slide_number in pages]
        short = k.short_title.strip() or k.title[:30]
        excludes = [e.model_copy(update={"unit": t[0]}) for e in k.excludes if (t := links([e.unit], kid))]
        out.append(k.model_copy(update={
            "id": kid, "prerequisites": links(k.prerequisites, kid), "supporting": links(k.supporting, kid),
            "excludes": excludes, "source_refs": refs, "short_title": short,
        }))
    return _drop_cycles(out)


def _drop_cycles(kus: list[UploadKU]) -> list[UploadKU]:
    """Keeps each prerequisite unless it would close a cycle among this deck's KUs (earlier lectures cannot)."""
    edges: dict[str, list[str]] = {k.id: [] for k in kus}

    def reaches(a: str, b: str) -> bool:
        stack, seen = [a], set()
        while stack:
            x = stack.pop()
            if x == b:
                return True
            if x in seen:
                continue
            seen.add(x)
            stack.extend(edges.get(x, []))
        return False

    out = []
    for k in kus:
        kept = []
        for p in k.prerequisites:
            if p in edges and reaches(p, k.id):
                continue
            kept.append(p)
            if p in edges:
                edges[k.id].append(p)
        out.append(k.model_copy(update={"prerequisites": kept}))
    return out


# --------------------------------------------------------------------------
# the link pass (U7)
# --------------------------------------------------------------------------


class Link(BaseModel):
    ku_id: str  # a later lecture's KU
    prereq_id: str  # the newly processed lecture's KU it builds on


class LinkList(BaseModel):
    links: list[Link]


LINK_SYSTEM = """You connect Knowledge Units of a university course. One lecture's units have just been added; the course's later lectures were added before it.
Return the links where a LATER unit directly builds on a NEW unit: a student must know the new unit first to follow the later one.
Only direct prerequisites, not every related pair. Use the ids exactly as given. Return an empty list when there are none."""


def find_links(
    *,
    course_name: str,
    new_kus: list[EarlierKu],
    later_kus: list[EarlierKu],
    model: str = DEFAULT_MODEL,
    manifest: RunManifest | None = None,
) -> list[Link]:
    if not new_kus or not later_kus:
        return []
    prompt = (
        f"Course: {course_name}\n\n=== NEW UNITS ===\n{_earlier_text(new_kus)}\n\n"
        f"=== LATER UNITS ===\n{_earlier_text(later_kus)}"
    )
    out = structured(schema=LinkList, content=[text_block(prompt)], system=LINK_SYSTEM, stage="link_pass", model=model, max_tokens=4000, manifest=manifest)
    new_ids, later_ids = {k.id for k in new_kus}, {k.id for k in later_kus}
    seen: set[tuple[str, str]] = set()
    links = []
    for l in out.links:
        key = (l.ku_id, l.prereq_id)
        if l.ku_id in later_ids and l.prereq_id in new_ids and key not in seen:
            seen.add(key)
            links.append(l)
    return links
