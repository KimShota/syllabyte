"""
Plan, then write: the storyboard in two calls, the pictures first and the lines to them.

In one call the writer decided the picture and wrote the lines at once, and what the critic marked down most was
its plan of the picture: parts the lines name never drawn (the reward and the next state of a loop, r and theta of
a polar point), a trajectory drawn as a 3-box loop and then mostly cleared, every bar lit during a question
(runs/general-3, runs/modules-1). Educational-video work that plans before it writes (Code2Video: planner, coder,
critic) reports large gains over writing directly, and so did our own bisection run once code planned its steps
(visual alignment 3 -> 5). So:

  1. The planner (one call) sees the KU, its slides, the beat plan (who speaks and what each line does, not its
     words), the drawing rules, the kind's module and the template cards. For every beat it writes the template
     calls and, in a few words, the point its line will make. It owns the title and the colour key.
  2. Code settles that picture as it will render: the traced example's steps, the reveals held back, normalize,
     one fix call, broken calls dropped (storyboard.settle_picture, with the points standing in for the lines).
     Then it computes what each beat's picture shows, in words.
  3. The writer (one call) sees the dialogue rules, the casual phrases, each beat's word range, and under each
     beat what its picture shows and the planner's point, and writes only the lines. A draft the dialogue checks
     reject is written once more with their findings.
  4. As before: the lines are matched to the picture (match_lines), the voices start, and each beat's visual is
     written from its calls.

The default since 2026-11-07 (write_storyboard; SYLLABYTE_STORYBOARD=one_call for the one call): on 12 KUs it
scored level or better (coherence 5.67 -> 6.25, visual alignment 4.58 -> 4.83), on seven data-structure KUs clearly
better (visual alignment 4.14 -> 5.00, five up and none down; Dijkstra's lines now say the computed distances).
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, Field, create_model

from script_generation_agent.prompts import (
    _DIALOGUE_INTRO,
    _DIALOGUE_LEVEL_RULES,
    _STORYBOARD_DRAWING,
    SHARED_RUBRIC,
    build_script_prompt,
    level_brief,
    picture_brief,
    shared_rubric,
    voice_section,
)
from script_generation_agent.sequence import Sequence, as_sequence
from syllabyte_common.llm import structured, text_block
from syllabyte_common.models import KnowledgeUnit, SlideRef, TemplatedDialogueScript, TermColour

PLAN_STAGE = "storyboard_plan"
WRITE_STAGE = "storyboard_write"

# --------------------------------------------------------------------------
# The planner
# --------------------------------------------------------------------------

_PLAN_INTRO = """\
You are the picture planner of SyllaByte, which makes 70-100 second educational dialogue videos (vertical, \
9:16) in computer science and mathematics, grounded ONLY in the professor's own slides. You plan what the viewer \
sees; a second writer then writes the two characters' lines to say what your pictures show. So the pictures carry \
the lesson: a part of the idea you don't draw can't be pointed at, and a picture that changes with nothing to say \
about it is noise.

"""

_PLAN_TASK = """\
The tutoring plan is fixed: each beat in the schema is one line, named for its speaker and its step (e.g. \
b3_explainer_feedback), and its description says what that line does. {explainer} explains; {peer} is a classmate \
learning it, sometimes wrong. For every beat, in order, write:
  - `draw`: the template calls that draw what the viewer sees during that line;
  - `point`: in at most 15 plain words, what the line will say about that picture (the writer turns it into the \
character's words). Name the values and parts as the picture shows them.
Plan the whole video before the first call:
  - Pick the example from the slides (its real numbers, its real size when it fits) and the one diagram that \
shows the idea; create it in the first beat and keep acting on it.
  - List every part and quantity the lines will talk about, and give each a place in the picture, labelled, where \
it first comes up (a box, an edge label, a named point, a bar, a cell, a formula).
  - Give each beat's picture its beat's job: a question or predict line holds the picture or points at the \
candidates, never the answer; the wrong idea draws the wrong picture; the feedback line shows what holds instead; \
build lines take the next step; the end lines show the one big idea.
  - Give the video a `title` and a `colour_key` (the 2-4 things the pictures show again and again, each with its \
own colour, named in one or two words as the characters will say them). Use those colours in the calls.
  - Every segment cites the slides it uses (`source_refs`).

"""

_PLAN_EXAMPLE_NOTE = """\
An example of a finished plan at this viewer's level, on a different idea, to show the format and the bar (its \
points are the lines the writer then wrote): every picture moves with its line, and no picture shows an answer \
before its line.
"""


def planner_system_prompt(level: int | Sequence, prereq_titles: list[str] | None, *, explainer: str, peer: str,
                          templates: list[str] | None, family: str | None, example: str) -> str:
    from animation_agent.visuals.specs import template_cards
    from script_generation_agent.storyboard_modules import module_for, module_rules

    module = module_for(family)
    prereqs = "; ".join(f"“{t}”" for t in prereq_titles or [])
    prereq_line = (f"This idea builds on {prereqs}: the plan has a line where {explainer} recaps it in one plain "
                   "sentence." if prereqs else "This idea builds on nothing earlier in the course: no recap.")
    return (
        _PLAN_INTRO
        + _PLAN_TASK.format(explainer=explainer, peer=peer)
        + "The viewer's level\n"
        + level_brief(as_sequence(level, bool(prereq_titles)), prereq_line, explainer=explainer, peer=peer) + "\n"
        + _STORYBOARD_DRAWING.replace("{picture}", picture_brief(family, templates or [])
                                      + (module_rules(module) if module is not None else ""))
                             .replace("{cards}", template_cards(templates, auto_layout=True))
        + SHARED_RUBRIC + "\n"
        + _PLAN_EXAMPLE_NOTE
        + ("Its templates may not be yours: draw only with the templates listed above.\n" if templates else "")
        + example
    )


class PlanBeat(BaseModel):
    draw: list[str] = Field(description="the template calls that draw this line's picture")
    point: str = Field(description="what the line will say about it, at most 15 plain words")


def _describe_plan(beat) -> str:
    who = "The explainer" if beat.speaker == "explainer" else "The peer"
    out = f"{who}, step {beat.step}: {beat.does}"
    if beat.misconception:
        out += " The wrong idea: draw it as a ghost or a wrong step."
    return out


def plan_model(plan, slide_example: bool = False) -> type[BaseModel]:
    """One required field per planned beat, in order (as storyboard.storyboard_model), each a picture and a
    point. With `slide_example`, first the example the picture draws, which code checks (fidelity.py)."""
    from script_generation_agent.fidelity import SlideExample

    segments = {}
    for seg in plan:
        fields: dict = {"source_refs": (list[SlideRef], Field(description="the slides this segment uses"))}
        for k, beat in enumerate(seg.beats, 1):
            fields[beat.key(k)] = (PlanBeat, Field(description=_describe_plan(beat)))
        fields["sketches"] = (list[str], Field(
            description="[] unless no template can draw this segment: then one sentence per beat for an animator"))
        segments[seg.key] = (create_model(f"Plan_{seg.key}", **fields), Field(description=seg.phase))
    first = {"slide_example": (SlideExample, Field(description=(
        "the slides' own worked example that the picture draws, copied exactly; write it before the beats")))} \
        if slide_example else {}
    return create_model("PicturePlanBoard", title=(str, ...), colour_key=(list[TermColour], ...), **first,
                        **segments)


class ListedBeat(BaseModel):
    beat: str = Field(description="the beat's name from the list, e.g. deliver_1.b3_explainer_feedback")
    draw: list[str] = Field(description="the template calls that draw this line's picture")
    point: str = Field(description="what the line will say about it, at most 15 plain words")


class ListedSegment(BaseModel):
    segment: str
    source_refs: list[SlideRef]
    sketches: list[str]


def listed_plan_model(slide_example: bool = False) -> type[BaseModel]:
    """plan_model with its beats in a list: a level-1 plan's named beats (19 of them) compile to a grammar the API
    refuses ("The compiled grammar is too large"), which failed 4 of 15 video attempts in the 2026-11-24 pilot,
    each time after the picture program could not be drawn."""
    from script_generation_agent.fidelity import SlideExample

    first = {"slide_example": (SlideExample, Field(description="the slides' own worked example that the picture draws"))} \
        if slide_example else {}
    return create_model("ListedPlanBoard", title=(str, ...), colour_key=(list[TermColour], ...), **first,
                        beats=(list[ListedBeat], ...), segments=(list[ListedSegment], ...))


def listed_plan_prompt(plan) -> str:
    """The beats to fill, which plan_model's field names and descriptions say otherwise."""
    rows = [f"  - {seg.key}.{b.key(k)}: {_describe_plan(b)}" for seg in plan for k, b in enumerate(seg.beats, 1)]
    return ("\n\nWrite `beats` as one entry for each of these, in this order, with exactly these names:\n" + "\n".join(rows)
            + "\nWrite `segments` as one entry for each of " + ", ".join(seg.key for seg in plan)
            + ": the slides it uses, and sketches ([] unless no template can draw it: then one sentence per beat).")


def board_from_list(listed: BaseModel, plan, slide_example: bool = False) -> BaseModel:
    """The listed plan as plan_model's board. A beat the model left out holds the picture."""
    beats = {b.beat.strip(): b for b in listed.beats}
    segs = {s.segment.strip(): s for s in listed.segments}
    data: dict = {"title": listed.title, "colour_key": [t.model_dump() for t in listed.colour_key]}
    if slide_example:
        data["slide_example"] = listed.slide_example.model_dump()
    for seg in plan:
        s = segs.get(seg.key)
        data[seg.key] = {"source_refs": [r.model_dump() for r in s.source_refs] if s else [],
                         "sketches": list(s.sketches) if s else []}
        for k, b in enumerate(seg.beats, 1):
            got = beats.get(f"{seg.key}.{b.key(k)}") or beats.get(b.key(k) if len(plan) == 1 else "")
            data[seg.key][b.key(k)] = {"draw": list(got.draw) if got else [], "point": got.point if got else b.does}
    if not any(data[seg.key][b.key(k)]["draw"] for seg in plan for k, b in enumerate(seg.beats, 1)):
        raise ValueError("the listed plan names none of the planned beats")
    return plan_model(plan, slide_example=slide_example).model_validate(data)


def _ask_plan(plan, *, content_head: str, images: list, slide_example: bool, **kw) -> BaseModel:
    """The planner's board: named beats, or the same beats listed when that schema is too large to compile."""
    try:
        return structured(schema=plan_model(plan, slide_example=slide_example),
                          content=[text_block(content_head), *images], **kw)
    except Exception as e:
        if "grammar is too large" not in str(e):
            raise
        print(f"[storyboard] {kw.get('ku_id')}: the plan's schema is too large; asking for its beats as a list",
              file=sys.stderr, flush=True)
        listed = structured(schema=listed_plan_model(slide_example),
                            content=[text_block(content_head + listed_plan_prompt(plan)), *images], **kw)
        return board_from_list(listed, plan, slide_example)


def plan_to_script(board: BaseModel, plan, ku: KnowledgeUnit) -> TemplatedDialogueScript:
    """The planned picture as a script whose lines are the planner's points (until the writer writes them)."""
    from script_generation_agent.storyboard import _colour_key

    segments = []
    for seg in plan:
        filled = getattr(board, seg.key)
        beats = [getattr(filled, b.key(k)) for k, b in enumerate(seg.beats, 1)]
        sketches = list(filled.sketches)
        code = bool(sketches) and not any(pb.draw for pb in beats)
        segments.append({
            "phase": seg.phase,
            "source_refs": [r.model_dump() for r in filled.source_refs] or [r.model_dump() for r in ku.source_refs[:1]],
            "drawn": "code" if code else "templates",
            "beats": [{
                "narration": pb.point.strip() or "-", "speaker": b.speaker, "step": b.step,
                "misconception": b.misconception, "draw": [] if code else list(pb.draw),
                "visual": (sketches[k] if k < len(sketches) else pb.point) if code else "(drawn from its calls)",
            } for k, (b, pb) in enumerate(zip(seg.beats, beats))],
        })
    return TemplatedDialogueScript.model_validate({
        "ku_id": ku.id, "title": board.title, "style": "dialogue", "visuals": "templates",
        "colour_key": [t.model_dump() for t in _colour_key(board.colour_key)], "segments": segments,
    })


# --------------------------------------------------------------------------
# The writer
# --------------------------------------------------------------------------

_WRITE_TASK = """\
You write the lines of one short dialogue video whose pictures are planned and drawn already. Under each beat is \
what its picture shows while the line is spoken (computed from the animation itself, so it is always right) and \
the point the planner meant the line to make. Write every line so it says what its picture shows at that moment, \
in the character's voice. Where the planner's point and the picture differ, the picture wins: a line says the \
step its own picture takes, with that picture's numbers, and a step the picture hasn't reached yet waits for the \
line that shows it.

The beat plan is fixed. Each beat in the schema is named for its speaker and its tutoring step (e.g. \
b3_explainer_feedback), and its description says what the line does, how many words it has, and whether it \
carries a casual phrase. Fill in every beat in that order.
  - {explainer} (the explainer) knows the material and teaches it. {peer} (the peer) is a classmate learning it, \
like the viewer: curious, a bit sceptical, sometimes wrong, never laughed at. They use each other's names now \
and then.
  - Say the values and parts as the picture shows them (the middle value, the box, the bar, the cell), in words; \
never describe the screen ("the picture shows", "on screen").
  - A question or predict line asks without giving the answer: its picture holds it back on purpose. A beat \
marked "wrong idea" says the misconception with confidence; the next feedback line says why it is wrong and \
what holds instead.
  - "The picture stays as it is" means the line can talk about the picture before it.
  - A beat that writes a step of the working (a formula's next line) says that step: what it does and what it \
gives ("expand: one minus r squared, times r, is r minus r cubed"), never only its result.
  - A step of a proof says its reason, not only its result ("the remainder is smaller than d, so d can't go into it \
again"), and a feedback line answers the very question that was asked.
  - Subscripts are said plainly, "x n", "a one", never written x_n.
  - Each line says its point once, and right: never a line that corrects itself. Keep to each beat's word range: \
the whole script must come to {min_words}-{max_words} words.
  - Every segment cites the slides its lines come from (`source_refs`).

"""

_WRITE_EXAMPLE_NOTE = """\
An example at this viewer's level, on a different idea: each beat's picture as the writer saw it, then the line \
written for it.
"""


def writer_system_prompt(level: int | Sequence, prereq_titles: list[str] | None, *, explainer: str, peer: str,
                         lexicon: str, example: str) -> str:
    from script_generation_agent.storyboard import DIALOGUE_MAX_WORDS, DIALOGUE_MIN_WORDS

    prereqs = "; ".join(f"“{t}”" for t in prereq_titles or [])
    prereq_line = (f"This idea builds on {prereqs}: the plan has a line where {explainer} recaps it in one plain "
                   "sentence." if prereqs else "This idea builds on nothing earlier in the course: no recap.")
    seq_tone = getattr(level, "tone", "casual")
    rules = _DIALOGUE_LEVEL_RULES.replace("Give the video a `colour_key`",
                                          "The pictures already have a `colour_key` (given with the beats)")
    return (
        _DIALOGUE_INTRO
        + _WRITE_TASK.format(explainer=explainer, peer=peer, min_words=DIALOGUE_MIN_WORDS,
                             max_words=DIALOGUE_MAX_WORDS)
        + "The viewer's level\n"
        + level_brief(as_sequence(level, bool(prereq_titles)), prereq_line, explainer=explainer, peer=peer) + "\n"
        + rules
        + voice_section(seq_tone, lexicon, explainer=explainer, peer=peer)
        + shared_rubric(seq_tone) + "\n"
        + _WRITE_EXAMPLE_NOTE
        + example
    )


def _a_little_long(problem: str) -> bool:
    """Whether the only fault is a line a few words over the limit: after the rewrite it is kept, as a script over its
    word limit is. A 34-word line (the limit is 32) failed a whole video, and its retry paid for it again."""
    m = re.search(r"has (\d+) words, max (\d+) \(one sentence per beat\)", problem)
    return bool(m) and int(m.group(1)) <= int(m.group(2)) + LONG_LINE_SLACK


LONG_LINE_SLACK = 8

# How long a video's lines may run (plan/explanation-emphasis-plan.md D8, every emphasis alike). The dialogue videos
# run at about 2.4 spoken words a second, pictures included (runs/seq-prob, 2026-12-03: 320-366 words gave 131-154 s),
# so ~290 words is the two minutes a video aims for (plan/instructional-sequences-plan.md D4) and ~360 words the
# ~150 seconds it may run when the content needs it. Over the target, the lines are written once more with the longest
# lines named, and may keep up to the most only for content the KU needs; a rewrite over the most is trimmed once; one
# still over is kept and its length recorded (length_verdict): a failed video costs more than a long one.
LENGTH_TARGET_WORDS = 290
LENGTH_MAX_WORDS = 360
LENGTH_CAP_WORDS = LENGTH_TARGET_WORDS  # the name the first rule had


def length_verdict(words: int) -> str:
    """"target" (<= ~120 s), "over_target" (up to ~150 s, for content the KU needs) or "over_max" (kept, flagged)."""
    return "target" if words <= LENGTH_TARGET_WORDS else "over_target" if words <= LENGTH_MAX_WORDS else "over_max"


def too_long(script: TemplatedDialogueScript, plan, cap: int | None = None, show: int = 6) -> str | None:
    """The checker's note for a script over `cap` words: its count and the lines furthest over their ranges. Over the
    target, the note allows up to the most for needed content; over the most (cap=LENGTH_MAX_WORDS), it asks for a
    trim."""
    cap = LENGTH_TARGET_WORDS if cap is None else cap
    if script.word_count <= cap:
        return None
    over = []
    for seg, sp in zip(script.segments, plan):
        for k, (beat, bp) in enumerate(zip(seg.beats, sp.beats), 1):
            n = len(beat.narration.split())
            if bp.words[1] and n > bp.words[1]:
                over.append((n - bp.words[1], f"{sp.key}.{bp.key(k)} has {n} words (its range is "
                                              f"{bp.words[0]}-{bp.words[1]})"))
    longest = [text for _, text in sorted(over, key=lambda x: -x[0])[:show]]
    ranges = "keep every line to its word range" + (", above all " + "; ".join(longest) if longest else "")
    if cap >= LENGTH_MAX_WORDS:
        return (f"the script has {script.word_count} words, more than the {cap} a video may have at most (about 150 "
                f"seconds): cut it to {cap} or fewer, taking out repetition, banter and recap first; " + ranges)
    return (f"the script has {script.word_count} words, more than the {cap} that fit a two-minute video: aim for {cap}; "
            f"go past it, up to {LENGTH_MAX_WORDS}, only for content this KU needs at this level and emphasis (a step, "
            "a condition, a trace), never for repetition, banter or a longer recap; " + ranges)


class LineBeat(BaseModel):
    narration: str = Field(description="the line, said while its picture plays")


def lines_model(plan) -> type[BaseModel]:
    from script_generation_agent.storyboard import _describe

    segments = {}
    for seg in plan:
        fields: dict = {"source_refs": (list[SlideRef], Field(description="the slides this segment's lines use"))}
        for k, beat in enumerate(seg.beats, 1):
            fields[beat.key(k)] = (LineBeat, Field(description=_describe(beat)))
        segments[seg.key] = (create_model(f"Lines_{seg.key}", **fields), Field(description=seg.phase))
    return create_model("Lines", **segments)


def beats_listing(script: TemplatedDialogueScript, plan, said: list[list[str]]) -> str:
    """The planned beats as the writer reads them: each beat's picture (computed) and the planner's point."""
    out = [f"title: {script.title}",
           "colour_key: " + ", ".join(f"{t.term} = {t.colour}" for t in script.colour_key), ""]
    for seg, sp, seg_said in zip(script.segments, plan, said):
        out.append(f"{sp.key}:")
        for k, (beat, bp) in enumerate(zip(seg.beats, sp.beats), 1):
            picture = seg_said[k - 1] if seg.drawn_by == "templates" and k - 1 < len(seg_said) else beat.visual
            out.append(f"  {bp.key(k)}:\n    picture: {picture}\n    point: {beat.narration}")
            if bp.words[1]:  # the range sits beside the point, so a long point isn't copied out at its length
                out.append(f"    words: {bp.words[0]}-{bp.words[1]}")
            if bp.slang and bp.phrase:  # code picked it (slang.pick_phrases); the schema's description says it too
                out.append(f'    casual phrase: "{bp.phrase}"')
    return "\n".join(out)


def _with_lines(script: TemplatedDialogueScript, board: BaseModel, plan) -> TemplatedDialogueScript:
    data = script.model_dump(mode="json")
    for seg, sp in zip(data["segments"], plan):
        filled = getattr(board, sp.key)
        if filled.source_refs:
            seg["source_refs"] = [r.model_dump() for r in filled.source_refs]
        for k, (beat, bp) in enumerate(zip(seg["beats"], sp.beats), 1):
            beat["narration"] = getattr(filled, bp.key(k)).narration.strip()
    return TemplatedDialogueScript.model_validate(data)


# --------------------------------------------------------------------------
# The examples, in each call's form
# --------------------------------------------------------------------------


def _example_data(level: int, family: str | None) -> tuple[str, dict]:
    from script_generation_agent.storyboard_example import EXAMPLES
    from script_generation_agent.storyboard_modules import module_for

    module = module_for(family)
    if level == 2 and module is not None and module.example is not None:
        return module.ku, module.example
    return EXAMPLES[level]


def planner_example(level: int, family: str | None, *, explainer: str, peer: str) -> str:
    from script_generation_agent.storyboard_example import SEGMENT_KEYS

    ku, ex = _example_data(level, family)
    lines = [f"Knowledge Unit: {ku}", f"title: {ex['title']}",
             "colour_key: " + ", ".join(f"{t['term']} = {t['colour']}" for t in ex["colour_key"])]
    for key in SEGMENT_KEYS:
        lines.append(f"{key}:")
        for field, draw, narration in ex[key]:
            lines += [f"  {field}:", f"    draw: {draw}",
                      f"    point: {narration.format(explainer=explainer, peer=peer)}"]
    return "\n".join(lines) + "\n"


def write_example(level: int, family: str | None, *, explainer: str, peer: str) -> str:
    from animation_agent.visuals.calls import describe_script

    from script_generation_agent.slang import find_slang
    from script_generation_agent.storyboard_example import SEGMENT_KEYS

    ku, ex = _example_data(level, family)
    said = describe_script([[list(draw) for _, draw, _ in ex[key]] for key in SEGMENT_KEYS])
    lines = [f"Knowledge Unit: {ku}"]
    for key, seg_said in zip(SEGMENT_KEYS, said):
        lines.append(f"{key}:")
        for (field, _, narration), picture in zip(ex[key], seg_said):
            lines += [f"  {field}:", f"    picture: {picture}"]
            # shown as the writer's beats show it, so the example teaches using the named phrase, not its own
            lines += [f'    casual phrase: "{phrase}"' for phrase in find_slang(narration)[:1]]
            lines.append(f"    line: {narration.format(explainer=explainer, peer=peer)}")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# The whole step
# --------------------------------------------------------------------------


MIN_PICTURE_BEATS = 5  # a Picture that changes on fewer beats than this is a still with a caption


def _thin_picture(segments):
    """A problem when the plan makes a Picture but shows it changing on only a few of its beats, or None. In
    runs/picture-p4 several videos showed their Picture on one or two lines (an MLE's likelihood curve in one
    segment only) and spent the rest on formulas; the critic marked them down for a still picture."""
    from types import SimpleNamespace

    names = set()
    beats = changing = 0
    for draws in segments:
        for calls in draws or []:
            beats += 1
            for c in calls:
                if m := re.match(r"\s*(\w+)\s*=\s*Picture\(", c):
                    names.add(m.group(1))
            if any(re.match(rf"\s*{re.escape(n)}\.(show|step)\(", c) for n in names for c in calls):
                changing += 1
    if not names or beats < 2 * MIN_PICTURE_BEATS or changing >= MIN_PICTURE_BEATS:
        return None
    return SimpleNamespace(segment=0, beat=1, call=None, kind="other", message=(
        f"the Picture changes on only {changing} of the video's {beats} beats, so for most of the video it is a "
        "still; snap a state for each point the lines make (10-25 snapshots) and show one on most beats, from the "
        "first segment to the last (create the Picture in the video's first beat; a formula can sit beside it)"))


def script_segments_of(script):
    from animation_agent.visuals.calls import script_segments

    return script_segments(script)


def _picture_calls(segments) -> str:
    """How many calls of each kind the segments make on a Picture, for the log (a step dropped on the way shows)."""
    import re

    counts = {"Picture": 0, "show": 0, "step": 0, "other": 0}
    for draws in segments:
        for calls in draws or []:
            for c in calls:
                if "Picture(" in c:
                    counts["Picture"] += 1
                elif m := re.match(r"\s*\w+\.(show|step)\(", c):
                    counts[m.group(1)] += 1
                else:
                    counts["other"] += 1
    return ", ".join(f"{k} {v}" for k, v in counts.items())


def pictures_mode() -> str:
    """How a storyboard's picture is drawn: "grammar" (the default since 2026-11-14: a program the planner writes,
    plan/scene-grammar-plan.md) or "templates" (the per-topic templates that came before, kept as the way back:
    SYLLABYTE_PICTURES=templates, or the templates-video branch)."""
    return "templates" if os.environ.get("SYLLABYTE_PICTURES", "").strip().lower() == "templates" else "grammar"


def write_storyboard_planned(
    ku: KnowledgeUnit,
    corpus,
    *,
    level: int,
    prereq_titles: list[str] | None = None,
    model: str,
    manifest=None,
    on_lines_ready: Callable | None = None,
    writer_model: str,
    picture=None,
    example=None,
    focus: str | None = None,
    emphasis: str = "balanced",
    tone: str = "casual",
) -> TemplatedDialogueScript:
    """storyboard.write_storyboard in two calls: the picture planned, settled and described, then the lines
    written to it (module docstring). Same arguments; `example` is the traced worked example (or None)."""
    from animation_agent.visuals.calls import describe_script
    from animation_agent.visuals.trace import trace_brief

    from script_generation_agent.fidelity import example_problem, unsaid_steps
    from script_generation_agent.picture_plan import plan_picture
    from script_generation_agent.script_writer import ScriptValidationError, gather_source_material, validate_dialogue
    from script_generation_agent.slang import lexicon_for_prompt
    from script_generation_agent.storyboard import (
        _CREATES,
        _PLAN,
        STORYBOARD_EFFORT,
        _log,
        _over_limit,
        _redo_feedback,
        _traced,
        align_lines,
        drop_echoes,
        drop_false_cheers,
        fix_slang,
        match_lines,
        no_phrases,
        plain_example,
        settle_picture,
        skeleton,
        with_phrases,
        with_pictures,
    )
    from syllabyte_common.cast import load_cast

    text_context, image_blocks = gather_source_material(corpus, ku)
    if not text_context:
        raise ScriptValidationError(f"KU {ku.id} cites slides that don't resolve in the corpus: {ku.source_refs}")
    cast = load_cast()
    explainer, peer = cast.explainer.name, cast.peer.name
    grammar = pictures_mode() == "grammar"
    if grammar:  # a program draws the picture (scene grammar, P1)
        from script_generation_agent.picture_plan import GRAMMAR_PLAN

        picture, example = GRAMMAR_PLAN, None
    picture = picture or plan_picture(ku, model=model, manifest=manifest)
    phrase_key = ku.id + (focus or "")  # which casual phrase each slang line gets (slang.pick_phrases)
    # the video's instructional sequence: which moves it makes, from the level and the KU (sequence.py)
    from script_generation_agent.sequence import choose

    seq = choose(level, ku, has_prereqs=bool(prereq_titles), emphasis=emphasis, tone=tone)
    _log(ku.id, [f"sequence {seq.name}: {seq.reason}"])
    plan = with_phrases(skeleton(seq), phrase_key)
    allowed = set(picture.templates)
    if example is _PLAN:  # the traced worked example, planned as in one call
        from script_generation_agent.picture_plan import plan_example as plan_traced

        example = plan_traced(ku, picture, text_context, model=model, manifest=manifest, images=image_blocks)
    ku_prompt = build_script_prompt(ku, text_context)
    # `focus` (a misconception clip, misconception.py) steers every call that sees the KU: the picture and the lines
    head = ku_prompt.replace("Write the 5-segment CLT-bLM script for this Knowledge Unit now.", "") + (focus or "")

    # 1-2 (snapshot-led, plan/snapshot-led-beats-plan.md): the program alone, and the beats built from its
    # snapshots with every show call made by code; a program that can't be drawn falls back to the steps below.
    built = None
    if grammar:
        from script_generation_agent.snapshot_beats import beats_mode, plan_by_snapshots

        if beats_mode() == "snapshots":
            built = plan_by_snapshots(ku, head=head, image_blocks=image_blocks, text_context=text_context,
                                      level=level, prereq_titles=prereq_titles, explainer=explainer, peer=peer,
                                      model=writer_model, manifest=manifest, seq=seq)
    if built is not None:
        from animation_agent.visuals.calls import check_script

        from script_generation_agent.storyboard import _drop_broken

        script, segments, plan = built
        plan = with_phrases(plan, phrase_key)
        # code made every call, so nothing should be refused; whatever is still goes, as settle_picture would
        if broken := [p for p in check_script(segments, None, allowed) if p.call is not None]:
            _log(ku.id, [f"refused: {p.message[:160]}" for p in broken])
            segments = _drop_broken(segments, None, allowed)
        said = describe_script(segments)
    if built is None:
        # 1. The picture, planned (once more if it strays from the traced example or a creation call is refused).
        system = planner_system_prompt(seq, prereq_titles, explainer=explainer, peer=peer,
                                       templates=picture.templates, family=picture.family,
                                       example=planner_example(level, picture.family, explainer=explainer, peer=peer))
        prompt = head + "Plan the pictures for this Knowledge Unit now: every beat's calls, then its point."
        if example is not None:
            prompt += trace_brief(example)
        feedback = ""
        for attempt in range(2):
            board = _ask_plan(plan, content_head=prompt + feedback, images=image_blocks, slide_example=grammar,
                               system=system, stage=f"{PLAN_STAGE}_l{level}", ku_id=ku.id, model=writer_model,
                               effort=STORYBOARD_EFFORT, max_tokens=12000, manifest=manifest)
            if dump := os.environ.get("SYLLABYTE_PLAN_DUMP"):  # every planned board, to trace what later steps change
                Path(dump).mkdir(parents=True, exist_ok=True)
                (Path(dump) / f"{ku.id}-plan{attempt}.json").write_text(board.model_dump_json(indent=1))
            script = plan_to_script(board, plan, ku)
            _log(ku.id, [f"planned: {_picture_calls(script_segments_of(script))}"])
            script, off_trace = _traced(script, example, ku.id)
            refused = []
            if attempt == 0:
                from animation_agent.visuals.calls import check_script, script_segments

                segs = script_segments(script)
                refused = [p for p in check_script(segs, None, allowed)
                           if p.kind in ("other", "wrong_template") and p.call is not None
                           and _CREATES.match(segs[p.segment][p.beat - 1][p.call])]
                if (thin := _thin_picture(segs)) is not None:
                    refused.append(thin)
                if grammar and (stray := example_problem(getattr(board, "slide_example", None), segs,
                                                         text_context)) is not None:
                    refused.append(stray)
            if not (off_trace or refused):
                break
            _log(ku.id, [f"the plan is drawn again: {'; '.join(p.message for p in off_trace + refused)[:400]}"])
            feedback = _redo_feedback(off_trace + refused)

        # 2. Settled as it will render, and described.
        segments = settle_picture(script, ku_id=ku.id, model=model, manifest=manifest, system=system, allowed=allowed,
                                  main=picture.main, trace=example, keep_echo=True)
        said = describe_script(segments)
        _log(ku.id, [f"settled: {_picture_calls(segments)}"])

    # 3. The lines, written to the pictures. The academic tone (plan/dialogue-tone-plan.md) changes only this step on:
    # the pictures above are planned exactly as for the casual tone, so the two videos show the same thing.
    if seq.tone == "academic":
        plan = no_phrases(plan)
    wsystem = writer_system_prompt(seq, prereq_titles, explainer=explainer, peer=peer, lexicon=lexicon_for_prompt(),
                                   example=plain_example(write_example(level, picture.family, explainer=explainer,
                                                                       peer=peer), seq.tone))
    listing = beats_listing(script, plan, said)
    wprompt = head + "The pictures, beat by beat:\n" + listing + "\n\nWrite every beat's line now."
    feedback, problems, best, long_draft, trim = "", [], None, None, False
    for attempt in range(3):
        if attempt == 2 and not trim:  # a third call only to trim a rewrite past the most a video may have
            break
        lines = structured(schema=lines_model(plan), content=[text_block(wprompt + feedback), *image_blocks],
                           system=wsystem, stage=f"{WRITE_STAGE}_l{level}", ku_id=ku.id, model=writer_model,
                           max_tokens=6000, manifest=manifest)
        written = _with_lines(script, lines, plan)
        _log(ku.id, fix_slang(written, plan, (explainer, peer), tone=seq.tone))
        found = validate_dialogue(written, seq.refute, seq.tone)
        problems = [p for p in found if not _over_limit(p, written) and not (attempt and _a_little_long(p))]
        if attempt == 0 and (long := too_long(written, plan)):
            if not problems:
                long_draft = written  # kept if the shorter rewrite fails another check
            problems = problems + [long]
        elif attempt == 1 and not problems and (long := too_long(written, plan, cap=LENGTH_MAX_WORDS)):
            long_draft, problems, trim = written, [long], True  # the rewrite passed all else: kept if the trim fails
        elif len(problems) < len(found):
            _log(ku.id, [f"kept at {written.word_count} words, over the limit"])
        if not problems:
            best = written
            break
        _log(ku.id, [f"lines rejected: {'; '.join(problems)}"])
        feedback = ("\n\nYour previous lines were rejected by the automatic checker: " + "; ".join(problems)
                    + ". Fix these.")
    if best is None and long_draft is not None:
        _log(ku.id, [f"the shorter lines failed ({'; '.join(problems)}): kept the first at {long_draft.word_count} "
                     "words"])
        best = long_draft
    if best is None:
        raise ScriptValidationError(f"KU {ku.id}: {'; '.join(problems)}")

    # 4. As in one call: matched to the picture, the voices start, the visuals written. A note that repeats the
    # line it was planned for goes (it was kept while the lines were only points). The voices start on these lines
    # now, beside the line check: it rewrites few lines, and only those are spoken again (tts caches each line).
    if on_lines_ready is not None:
        on_lines_ready(best)
    segments = drop_echoes(segments, [[b.narration for b in seg.beats] for seg in best.segments], ku.id)
    segments, notes = align_lines(best, segments, example, ku.id)
    # each step of the working on screen has a line that says it (fidelity.py); the line call rewrites those
    unsaid = unsaid_steps(segments, [[b.narration for b in seg.beats] for seg in best.segments],
                          [[(b.step, bool(b.misconception)) for b in seg.beats] for seg in best.segments])
    if unsaid:
        _log(ku.id, [f"segment {s} beat {b + 1}: {why}" for (s, b), why in unsaid.items()])
        notes = {**unsaid, **(notes or {})}
    script = match_lines(best, ku_id=ku.id, model=model, manifest=manifest, allowed=allowed, segments=segments,
                         accept=lambda s: not [p for p in validate_dialogue(s, seq.refute, seq.tone)
                                               if not _over_limit(p, s) and not _a_little_long(p)], notes=notes)
    # a line that cheers its answer ("that tracks") keeps the cheer only if its picture shows that answer; on a
    # copy, since match_lines may hand back `best` itself and a changed line must be spoken again below
    script = script.model_copy(deep=True)
    _log(ku.id, drop_false_cheers(script, describe_script(segments)))
    _log(ku.id, [f"final: {_picture_calls(segments)}"])
    spoken = lambda sc: [[b.narration for b in seg.beats] for seg in sc.segments]  # noqa: E731
    if on_lines_ready is not None and spoken(script) != spoken(best):  # the line check rewrote some: speak those
        on_lines_ready(script)
    print(f"[storyboard] {ku.id}: planned, then written", file=sys.stderr, flush=True)
    out = with_pictures(script, segments, ku_id=ku.id, allowed=allowed)
    verdict = length_verdict(out.word_count)
    if verdict != "target":
        _log(ku.id, [f"{out.word_count} words: {verdict.replace('_', ' ')} ({LENGTH_TARGET_WORDS} target, "
                     f"{LENGTH_MAX_WORDS} most)"])
    out.sequence = {"name": seq.name, "reason": seq.reason, "emphasis": seq.emphasis, "tone": seq.tone, "words": out.word_count,
                    "length": verdict}
    return out


__all__ = ["PLAN_STAGE", "WRITE_STAGE", "planner_example", "plan_model", "planner_system_prompt", "lines_model",
           "write_example", "write_storyboard_planned", "writer_system_prompt"]
