"""
Snapshot-led beats: every point a step of the picture (plan/snapshot-led-beats-plan.md).

Before this, two plans were made apart and met only by luck: the beat plan, fixed by code (storyboard.skeleton: 17
beats at level 2), and the picture program, whose snapshots the planner then handed out to the beats. With fewer
steps in the program than points in the plan, most points got no picture change, and the critic's main complaint
in runs/va1-va3 was a still picture under a line bringing in something new. Rounds of checks did not move visual
alignment past noise (4.0-4.8).

So the beats are built from the picture instead:
  1. The planner writes only the program (and the title, colour key, slide example), each snapshot tagged with the
     part of the video it belongs to: snap(caption, name=..., part='deliver_1'), and wrong=True for the wrong idea.
  2. Code runs it and checks the snapshot count of each part against a band (BANDS); a program outside it, or one
     that fails or doesn't fit, is sent back once with what is wrong.
  3. Code builds each part's beats: the tutoring roles stay (the hook, the wrong idea and its feedback, the predict
     line and its answer, the restatement), and the part's build beats are as many as its snapshots, one each, in
     order. Code writes every p.show(snap=...) call, so a line can't be out of step with its picture or jump ahead.
  4. The writer writes the lines as before, each point-making line now with exactly one change to say.

A program that still fails after the redraw returns None, and the storyboard is planned the way it was before.
"""

from __future__ import annotations

import os
import sys

from pydantic import Field, create_model

from script_generation_agent.storyboard import BeatPlan, SegmentPlan, _budget, _colour_key
from syllabyte_common.llm import structured, text_block
from syllabyte_common.models import SlideRef, TemplatedDialogueScript, TermColour

from script_generation_agent.sequence import (  # noqa: E402  (the instructional sequence: sequence.py)
    BUILD, LAST_BUILD, PARTS, PHASES, Sequence, Slot, as_sequence, part_lines,
)

# snapshots per part at Level 2 (each sequence has its own: sequence.Part.band): one line each, so 14-18 lines in all
# (about 225 words)
BANDS = {p: part.band for p, part in as_sequence(2).parts.items()}
MAX_DELIVER = 10  # the two deliver parts together
PICTURE = "p"
MAX_PROGRAMS = 3  # the first, a redraw, and one more only for a program that still can't run or fit


def beats_mode() -> str:
    """How a grammar storyboard's beats are made: "snapshots" (built from the program's snapshots, the default on
    this branch) or "planned" (the fixed skeleton, its snapshots handed out by the planner: SYLLABYTE_BEATS=planned)."""
    return "planned" if os.environ.get("SYLLABYTE_BEATS", "").strip().lower() == "planned" else "snapshots"


def roles(level: int | Sequence, has_prereqs: bool = False) -> dict[str, tuple[list[Slot], list[Slot]]]:
    """Each part's lines before its build lines (lead) and after them (tail), from the video's instructional
    sequence (sequence.py; a level alone gets that level's default); the build lines between are one per snapshot
    left."""
    return as_sequence(level, has_prereqs).roles()


# --------------------------------------------------------------------------
# The snapshots, by part, and the band
# --------------------------------------------------------------------------


def by_part(snaps: list[dict]) -> tuple[dict[str, list[dict]], list[str]]:
    """The snapshots of each part, in order, and what code had to decide: a snapshot with no part, or with a part
    earlier than one already reached, belongs to the part running at that point (the first to prepare)."""
    out: dict[str, list[dict]] = {p: [] for p in PARTS}
    log, at = [], 0
    for s in snaps:
        part = s.get("part")
        if part in PARTS and PARTS.index(part) >= at:
            at = PARTS.index(part)
        else:
            log.append(f"snapshot {s['name']!r} ({part or 'no part'}) put in {PARTS[at]}")
        out[PARTS[at]].append(s)
    return out, log


def band_problems(snaps: list[dict], level: int | Sequence) -> list[str]:
    """What is wrong with the program's snapshots as the video's steps, in words for the planner; [] when none."""
    seq = as_sequence(level)
    problems = []
    untagged = [s["name"] for s in snaps if s.get("part") not in PARTS]
    if untagged:
        problems.append(f"snapshots {', '.join(map(repr, untagged[:6]))} name no part: give every snap() its part "
                        f"({', '.join(PARTS)})")
    order = [PARTS.index(s["part"]) for s in snaps if s.get("part") in PARTS]
    if any(b < a for a, b in zip(order, order[1:])):
        problems.append("the snapshots' parts are out of order: the program snaps prepare's first, then "
                        "initiate's, deliver_1's, deliver_2's and end's")
    parts, _ = by_part(snaps)
    counts = {p: len(parts[p]) for p in PARTS}
    for p in PARTS:
        lo, hi = seq.parts[p].band
        if not lo <= counts[p] <= hi:
            problems.append(f"{p} has {counts[p]} snapshots; it needs {lo if lo == hi else f'{lo}-{hi}'}")
    if (n := counts["deliver_1"] + counts["deliver_2"]) > MAX_DELIVER:
        problems.append(f"the two deliver parts have {n} snapshots together; at most {MAX_DELIVER}, so the video "
                        "stays under 100 seconds (merge two small steps into one)")
    wrong_at = seq.wrong_at()
    for p, k in sorted(wrong_at):
        if len(parts[p]) > k and not parts[p][k].get("wrong"):
            nth = ("first", "second", "third", "fourth")[k] if k < 4 else f"number {k + 1}"
            problems.append(f"{p}'s {nth} snapshot is the wrong idea's state (wrong=True): the peer's "
                            "misconception, drawn")
    stray = [s["name"] for p in PARTS for k, s in enumerate(parts[p]) if s.get("wrong") and (p, k) not in wrong_at]
    if stray:
        where = " or ".join(f"{p}'s snapshot {k + 1}" for p, k in sorted(wrong_at))
        names = ", ".join(map(repr, stray))
        problems.append(f"wrong=True marks only the wrong idea ({where}), not {names}" if wrong_at else
                        f"this video stages no wrong idea: take wrong=True off {names}")
    return problems


def _clamp(snaps: list[dict], hi: int, wrong_at: int | None = None) -> list[dict]:
    """At most `hi` snapshots, keeping the first ones and the last (the part's result); the ones between that go
    are passed over (the next show animates from the one before). In a part that stages the wrong idea
    (`wrong_at`: its snapshot's place, Part.wrong_index) the wrong idea's snapshot is always kept, in its place:
    passing it over left the peer's wrong idea without its picture and put a build line before its correction
    (live run, 2026-12-03)."""
    if len(snaps) <= hi:
        return snaps
    w = next((i for i, s in enumerate(snaps) if s.get("wrong")), None)
    if wrong_at is None or w is None:
        return snaps[:hi - 1] + snaps[-1:]
    before = snaps[:w][:wrong_at]
    room = hi - len(before) - 1
    after = snaps[w + 1:]
    if len(after) > room:
        after = (after[:room - 1] + after[-1:]) if room > 0 else []
    return before + [snaps[w]] + after


# --------------------------------------------------------------------------
# The beats
# --------------------------------------------------------------------------


def build_beats(snaps: list[dict], level: int | Sequence, has_prereqs: bool = False,
                ) -> tuple[list[SegmentPlan], list[list[str | None]], list[str]]:
    """The beat plan built from the snapshots (word ranges budgeted as storyboard.skeleton's), the snapshot each
    beat shows, and what code decided on the way (a part's snapshots placed or passed over). `level` is the
    video's instructional sequence (sequence.py), or a level for its default one."""
    seq = as_sequence(level, has_prereqs)
    parts, log = by_part(snaps)
    if not parts["prepare"]:  # the picture opens on the program's first snapshot, under the hook
        first = next(p for p in PARTS if parts[p])
        parts["prepare"] = [parts[first].pop(0)]
        log.append(f"snapshot {parts['prepare'][0]['name']!r} put in prepare: the video opens on it")
    for p in PARTS:
        hi = seq.parts[p].band[1]
        if len(parts[p]) > hi:
            log.append(f"{p}: {len(parts[p]) - hi} of its {len(parts[p])} snapshots passed over")
            parts[p] = _clamp(parts[p], hi, seq.parts[p].wrong_index())
    while len(parts["deliver_1"]) + len(parts["deliver_2"]) > MAX_DELIVER:
        p = max(("deliver_2", "deliver_1"), key=lambda q: len(parts[q]))
        log.append(f"{p}: a snapshot passed over to keep the video short")
        parts[p] = _clamp(parts[p], len(parts[p]) - 1)
    plan, shown = [], []
    for p in PARTS:
        beats = part_lines(parts[p], seq.parts[p])
        plan.append(SegmentPlan(PHASES[p], p, [BeatPlan(s.speaker, s.step, s.does, misconception=s.misconception,
                                                        slang=bool(s.move), move=s.move) for s, _ in beats]))
        shown.append([name for _, name in beats])
    return _budget(plan), shown, log


def picture_call(program: list[str]) -> str:
    """The call that creates the Picture with the whole program (each line in double quotes, its strings single)."""
    lines = [line.replace('"', "'") if "'" not in line else line for line in program]
    return f"{PICTURE} = Picture(program=[" + ", ".join(f'"{line}"' for line in lines) + "])"


def calls_for(program: list[str], shown: list[list[str | None]], first: str) -> list[list[list[str]]]:
    """Each beat's calls: the first beat creates the Picture (it opens on the program's first snapshot, `first`),
    and every beat that shows a snapshot shows it by name."""
    out, made = [], False
    for names in shown:
        seg = []
        for name in names:
            calls = []
            if not made:
                calls.append(picture_call(program))
                made = True
                if name == first:
                    name = None
            if name is not None:
                calls.append(f"{PICTURE}.show(snap='{name}')")
            seg.append(calls)
        out.append(seg)
    return out


# --------------------------------------------------------------------------
# The planner: the program, and only the program
# --------------------------------------------------------------------------


_PROGRAM_TASK = """\
You write the picture program for the whole video. Code runs it and builds the video from its snapshots: each \
snapshot gets one line, in the program's order, and is on screen while that line is spoken. So the snapshots are \
the video's steps: plan them as the lesson. {explainer} explains; {peer} is a classmate learning it. The video has five parts, and every snap() names its part (snap('caption', name='...', part='...')):
{parts}
At most {max_deliver} snapshots across the two deliver parts, so the video stays 70-100 seconds. The question \
lines, the predict line and the last line keep the picture as it is: they need no snapshot of their own.
Plan the whole video before the first line of the program:
  - Pick the example from the slides (its real numbers, its real size when it fits) and the diagram that shows \
the idea; draw it from the first snapshot and keep acting on it.
  - List every part and quantity the lines will talk about, and give each a place in the picture, labelled, where \
it first comes up. A formula the lines work through is a formula view, each of its steps a snapshot.
  - One change per snapshot, the change its line will say: a snapshot that changes nothing leaves its line \
nothing to point at, and one that changes three things gets one line for all three.
  - More steps, not a bigger drawing: most snapshots change what is already there (mark a node, light a cell \
or a code line, write a value, highlight a term), so the drawing stays inside "What fits" below (about 7 \
messages, 4 frames, one timeline alone). Every wrong=True stays when you rewrite the program.
  - Give the video a `title` and a `colour_key` (the 2-4 things the pictures show again and again, each with its \
own colour, named in one or two words as the characters will say them), and style those things in the program \
with the matching style word (YELLOW is current, TEAL visited, GREEN found, ORANGE compare, RED red, BLUE blue).
  - `source_refs`: the slides the video uses.

"""

def picture_area(ku) -> str | None:
    """The area whose picture brief a topic gets (scene/brief.py), from its title and summary; None (the whole
    brief) when no area leads, or with SYLLABYTE_BRIEF=full."""
    from animation_agent.scene.brief import area_of

    if os.environ.get("SYLLABYTE_BRIEF") == "full":
        return None
    return area_of(f"{ku.title}. {getattr(ku, 'summary', '') or ''}")


def program_parts(seq: Sequence, *, explainer: str, peer: str) -> str:
    """What each part's snapshots show, in the sequence's order, for the planner."""
    out = []
    for p in PARTS:
        lo, hi = seq.parts[p].band
        out.append(f"  - {p} ({lo}-{hi} snapshots): "
                   + seq.parts[p].program.format(explainer=explainer, peer=peer))
    return "\n".join(out)


def program_system_prompt(level: int | Sequence, prereq_titles: list[str] | None, *, explainer: str, peer: str,
                          area: str | None = None) -> str:
    from animation_agent.scene.brief import brief

    from script_generation_agent.prompts import SHARED_RUBRIC, level_brief
    from script_generation_agent.storyboard_plan import _PLAN_INTRO

    seq = as_sequence(level, bool(prereq_titles))
    prereqs = "; ".join(f"“{t}”" for t in prereq_titles or [])
    prereq_line = (f"This idea builds on {prereqs}: {explainer} recaps it in one plain sentence early on (the "
                   "prepare part)." if prereqs else "This idea builds on nothing earlier in the course: no recap.")
    return (
        _PLAN_INTRO
        + _PROGRAM_TASK.format(explainer=explainer, peer=peer, max_deliver=MAX_DELIVER,
                               parts=program_parts(seq, explainer=explainer, peer=peer))
        + "The viewer's level\n" + level_brief(seq, prereq_line, explainer=explainer, peer=peer) + "\n"
        + brief(area)
        + SHARED_RUBRIC + "\n"
    )


def program_model():
    from script_generation_agent.fidelity import SlideExample

    return create_model(
        "PictureProgram",
        title=(str, ...),
        colour_key=(list[TermColour], ...),
        slide_example=(SlideExample, Field(description=(
            "the slides' own worked example that the picture draws, copied exactly; write it before the program"))),
        program=(list[str], Field(description=(
            "the picture program, one string per line, indentation kept; its strings in single quotes, TeX in raw "
            "strings; every snap() names its part"))),
        source_refs=(list[SlideRef], Field(description="the slides the video uses")),
    )


def program_problems(program: list[str], level: int | Sequence) -> tuple[list[dict], list[str]]:
    """The program's snapshots, and why it can't be drawn as the video's steps ([] when it can). A program that
    can't run or doesn't fit has no snapshots."""
    from animation_agent.visuals.specs import PictureParams, _picture_problem, picture_snapshots, picture_source

    try:
        program = PictureParams(program=program).program
    except Exception as e:  # pydantic's message names the problem
        return [], [str(e).split("\n", 2)[-1].strip()[:400]]
    if (problem := _picture_problem(picture_source(program), "full")) is not None:
        return [], [problem]
    snaps = picture_snapshots(program)
    return snaps, band_problems(snaps, level) + dropped_labels(snaps)


def dropped_labels(snaps: list[dict]) -> list[str]:
    """The labels the layout had to leave out, as a problem the planner can fix with shorter text. They used to be
    left out silently: in runs/bench1-2 a race condition's timeline blocks ('load 5', 'store 6', each block 0.55
    units wide) lost every label, and the critic could not read the interleaving."""
    from animation_agent.scene.api import PictureError
    from animation_agent.scene.layout import plan_groups
    from animation_agent.visuals.specs import _dialogue_area

    try:
        groups = plan_groups(snaps, *_dialogue_area("full"))
    except PictureError:
        return []
    out: list[str] = []
    for _ids, lay in groups:
        for view in lay.math.values():
            for text in getattr(view, "dropped", None) or []:
                if str(text) not in out and str(text) not in AXIS_NAMES:
                    out.append(str(text))
    if not out:
        return []
    shown = ", ".join(repr(t) for t in out[:6])
    return [f"these labels don't fit where they go and are left out of the picture: {shown}. Keep the numbers "
            "the captions rely on: shorten them (a symbol or an abbreviation), label fewer things on that view, or "
            "give it more room (hide a view it shares the frame with)"]


AXIS_NAMES = {"x", "y", "z"}  # a crowded 3D axis drops its own name; nothing the planner can change


def _feedback(program: list[str], problems: list[str], drawn: bool) -> str:
    # In runs/va4, 3 of 4 first programs didn't fit or didn't run (9 messages in a sequence, a timeline beside a
    # table, a frame title too long): more snapshots tempt a bigger drawing, and a redraw that cut snapshots to fit
    # would lose the steps. Keep the example and steps; change the simultaneous views for fit failures,
    # and fix runtime errors directly rather than telling the planner to shrink an unrelated drawing.
    layout_failure = any("fit" in p or "views on screen" in p for p in problems)
    keep = ("" if drawn else
            " Keep the slide's worked example and every snapshot, its part and its wrong=True. "
            + ("Change which views are visible: v.hide() keeps its state, v.show() restores it. Hide a view "
               "before creating its replacement. Show the diagram and supporting working in separate steps "
               "when needed; do not repeat the refused combination. Code handles sizing and placement."
               if layout_failure else "Fix the program error without removing the teaching steps."))
    return ("\n\nYour previous program:\n" + "\n".join(program)
            + "\n\nThe automatic checker refused it:\n" + "\n".join(f"  - {p}" for p in problems)
            + "\nWrite it again with these fixed, changing only what you must." + keep)


def plan_by_snapshots(ku, *, head: str, image_blocks: list, text_context: str, level: int,
                      prereq_titles: list[str] | None, explainer: str, peer: str, model: str, manifest=None,
                      stage: str = "storyboard_program", seq: Sequence | None = None):
    """The planned picture and the beats built from it, as (script whose lines are the snapshots' captions, the
    calls per segment and beat, the beat plan), or None when the program can't be drawn after one redraw. `seq`:
    the video's instructional sequence (sequence.choose for this KU and level when not given)."""
    from script_generation_agent.fidelity import example_problem
    from script_generation_agent.sequence import choose
    from script_generation_agent.storyboard import STORYBOARD_EFFORT, _log

    seq = seq or choose(level, ku, has_prereqs=bool(prereq_titles))

    area = picture_area(ku)
    print(f"[storyboard] {ku.id}: picture brief for {area or 'every area'}", file=sys.stderr, flush=True)
    system = program_system_prompt(seq, prereq_titles, explainer=explainer, peer=peer, area=area)
    prompt = head + "Write the picture program for this Knowledge Unit now: the whole video's steps, each tagged."
    # What a redraw shares with the first request: the prompt and the slides, marked for the prompt cache, with the
    # checker's feedback after them. Most programs get a redraw (293 redraws to 301 first programs in runs/ to
    # 2026-11-19), and it now reads the prompt and slides from the cache at a twentieth of the input price instead of
    # sending them again. The first request is what it was, plus the cache mark.
    shared = [text_block(prompt), *image_blocks]
    shared[-1] = {**shared[-1], "cache_control": {"type": "ephemeral"}}
    feedback, board, snaps, problems = "", None, [], []
    for attempt in range(MAX_PROGRAMS):
        content = shared + ([text_block(feedback.lstrip())] if feedback else [])
        board = structured(schema=program_model(), content=content,
                           system=system, stage=f"{stage}_l{level}", ku_id=ku.id, model=model,
                           effort=STORYBOARD_EFFORT, max_tokens=10000, manifest=manifest)
        if dump := os.environ.get("SYLLABYTE_PLAN_DUMP"):
            from pathlib import Path

            Path(dump).mkdir(parents=True, exist_ok=True)
            (Path(dump) / f"{ku.id}-program{attempt}.json").write_text(board.model_dump_json(indent=1))
        snaps, problems = program_problems(board.program, seq)
        if snaps:
            plan, shown, _ = build_beats(snaps, seq)
            segments = calls_for(board.program, shown, snaps[0]["name"])
            if (stray := example_problem(board.slide_example, segments, text_context)) is not None:
                problems.append(stray.message)
        counts = ", ".join(f"{p} {n}" for p, n in _counts(snaps).items()) if snaps else "no snapshots"
        _log(ku.id, [f"program {attempt + 1}: {len(board.program)} lines; snapshots {counts}"])
        if not problems or attempt + 1 == MAX_PROGRAMS or (snaps and attempt >= 1):
            break  # a program that runs and fits gets one redraw; one that can't be drawn, two
        _log(ku.id, [f"the program is written again: {'; '.join(problems)[:500]}"])
        feedback = _feedback(board.program, problems, bool(snaps))
    if not snaps:
        print(f"[storyboard] {ku.id}: the program can't be drawn ({'; '.join(problems)[:300]}); planning the "
              "beats as before", file=sys.stderr, flush=True)
        return None
    if problems:
        _log(ku.id, [f"built with the program as it is: {'; '.join(problems)[:300]}"])
    plan, shown, decided = build_beats(snaps, seq)
    _log(ku.id, decided)
    program = board.program
    segments = calls_for(program, shown, snaps[0]["name"])
    captions = {s["name"]: s["caption"].strip() for s in snaps}
    refs = [r.model_dump() for r in board.source_refs] or [r.model_dump() for r in ku.source_refs[:1]]
    data = {
        "ku_id": ku.id, "title": board.title, "style": "dialogue", "visuals": "templates",
        "colour_key": [t.model_dump() for t in _colour_key(board.colour_key)],
        "segments": [{
            "phase": sp.phase, "source_refs": refs, "drawn": "templates",
            "beats": [{"narration": (captions.get(name) if name else None) or b.does, "speaker": b.speaker,
                       "step": b.step, "misconception": b.misconception, "draw": calls,
                       "visual": "(drawn from its calls)"}
                      for b, name, calls in zip(sp.beats, names, seg)],
        } for sp, names, seg in zip(plan, shown, segments)],
    }
    _log(ku.id, ["beats from snapshots: " + ", ".join(f"{sp.key} {len(sp.beats)}" for sp in plan)
                 + f" ({sum(len(sp.beats) for sp in plan)} lines)"])
    return TemplatedDialogueScript.model_validate(data), segments, plan


def _counts(snaps: list[dict]) -> dict[str, int]:
    parts, _ = by_part(snaps)
    return {p: len(parts[p]) for p in PARTS}


__all__ = ["BANDS", "PARTS", "band_problems", "beats_mode", "build_beats", "by_part", "calls_for", "picture_call",
           "plan_by_snapshots", "program_parts", "program_problems", "program_system_prompt", "roles"]
