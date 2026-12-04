"""
Script writing — Component 3 (Script Generation Agent), Week-1 scope.

Gathers the specific slides a Knowledge Unit cites (text + rendered PNG, if
available) as the ONLY grounding material, then calls Claude for a
structured Script. Hard, code-side checks run before the LLM critic ever
sees the output — cheap, deterministic checks catch cheap, deterministic
mistakes (wrong word count, missing refs, overlong beats) without
spending an extra LLM call.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from script_generation_agent.prompts import (
    DIALOGUE_MAX_WORDS,
    DIALOGUE_MIN_WORDS,
    SCRIPT_SYSTEM_PROMPT,
    build_script_prompt,
    dialogue_system_prompt,
    level_system_prompt,
)
from script_generation_agent.slang import MIN_SLANG, affirming, find_slang, lexicon_for_prompt, max_slang
from syllabyte_common.llm import DEFAULT_MODEL, image_block, structured, text_block

from syllabyte_common.models import (
    CourseCorpus,
    DialogueScript,
    KnowledgeUnit,
    RunManifest,
    Script,
    Slide,
)

Style = Literal["monologue", "dialogue"]
# How segments are drawn: LLM-written Manim code from each line's `visual` sentence, or the visual template
# library from each line's `draw` calls (plan/visual-template-library-plan.md; dialogue only for now).
Visuals = Literal["codegen", "templates"]

MIN_WORDS = 150
MAX_WORDS = 220
# The prompt asks for <=25; the slack avoids rejecting a whole script (and
# crashing the run) over one slightly long sentence.
MAX_BEAT_WORDS = 32


class ScriptValidationError(Exception):
    pass


def gather_source_material(corpus: CourseCorpus, ku: KnowledgeUnit) -> tuple[str, list[dict]]:
    """Returns (text_context, image_blocks) for every slide the KU cites."""
    text_parts: list[str] = []
    image_blocks: list[dict] = []
    seen: set[tuple[str, int]] = set()

    for ref in ku.source_refs:
        key = (ref.deck_name, ref.slide_number)
        if key in seen:
            continue
        seen.add(key)
        slide: Slide | None = corpus.slide_by_ref(ref.deck_name, ref.slide_number)
        if slide is None:
            continue
        text_parts.append(
            f"[{ref.deck_name} — slide {ref.slide_number}]\n{slide.text}"
            + (f"\n(notes: {slide.notes})" if slide.notes else "")
        )
        if slide.image_path and Path(slide.image_path).exists():
            image_blocks.append(image_block(slide.image_path))

    if not text_parts:
        # none of its slides resolve (numbering the deck doesn't share): a short cited deck stands in whole, so
        # the video is made from the right lecture rather than not at all
        for deck in corpus.decks:
            if deck.name in {r.deck_name for r in ku.source_refs} and len(deck.slides) <= MAX_WHOLE_DECK:
                for slide in deck.slides:
                    text_parts.append(f"[{deck.name} — page {slide.slide_number}]\n{slide.text}")
    return "\n\n".join(text_parts), image_blocks


MAX_WHOLE_DECK = 12


MAX_KEY_TERMS = 4


def validate_script(script: Script, *, min_words: int = MIN_WORDS, max_words: int = MAX_WORDS) -> list[str]:
    """Code-side checks. Returns a list of problems (empty = valid)."""
    problems: list[str] = []

    wc = script.word_count
    if not (min_words <= wc <= max_words):
        problems.append(f"word_count={wc}, expected {min_words}-{max_words}")

    if len(script.segments) != 5:
        problems.append(f"expected 5 segments, got {len(script.segments)}")

    expected_phases = ["prepare", "initiate", "deliver", "deliver", "end"]
    actual_phases = [s.phase for s in script.segments]
    if actual_phases != expected_phases:
        problems.append(f"phase order {actual_phases} != expected {expected_phases}")

    colours = [t.colour for t in script.colour_key]
    terms = [t.term.strip().lower() for t in script.colour_key]
    if len(script.colour_key) > MAX_KEY_TERMS:
        problems.append(f"colour_key has {len(script.colour_key)} terms, max {MAX_KEY_TERMS}")
    if len(set(colours)) != len(colours):
        problems.append(f"colour_key gives two terms the same colour: {colours}")
    if len(set(terms)) != len(terms):
        problems.append(f"colour_key lists a term twice: {terms}")

    for i, seg in enumerate(script.segments):
        if not seg.source_refs:
            problems.append(f"segment {i} ({seg.phase}) has no source_refs")
        # `beats` (>=1 entry) is already enforced by Segment's Pydantic
        # min_length; check each beat is one short sentence with a visual.
        for j, beat in enumerate(seg.beats, 1):
            words = len(beat.narration.split())
            if words > MAX_BEAT_WORDS:
                problems.append(
                    f"segment {i} ({seg.phase}) beat {j} has {words} words, "
                    f"max {MAX_BEAT_WORDS} (one sentence per beat)"
                )
            if not beat.visual.strip():
                problems.append(f"segment {i} ({seg.phase}) beat {j} has no visual")

    return problems


MAX_TURN_BEATS = 3
NO_SLANG_STEPS = ("objective", "check")


# After the video's pause (the peer's predict question) the explainer's line says the answer AND why it holds
# (plan/checkpoint-answers-plan.md): a reason word, or the answer, a colon and how it follows ("Four: three to reach
# A, plus one more to C."). A bare answer ("It tends to e to the t squared over two.") leaves the viewer who just
# answered in the pause unable to check their reasoning.
# Only words that bring in a reason count: "so", "therefore", "thus" and "hence" bring in what follows FROM the answer
# ("it goes to zero, so the sample mean converges": runs/lecture-plan/prob-ch9/videos-L2-checkpoint2), not why it holds.
_REASON = re.compile(r"\b(?:because|since|given that|thanks to|due to|comes from|follows from|that's why|this is why|"
                     r"which is why|is why)\b", re.I)
_LEAD = re.compile(r"^\W*(?:and\s+)?so\b\W*", re.I)  # a line-opening "So, ..." links back; it gives no reason
_INTERJECTIONS = {"yes", "yep", "no", "nope", "right", "exactly", "correct", "true", "sure", "well", "okay", "ok",
                  "look", "see", "wait", "now", "yeah", "close", "nice"}


def gives_reason(line: str) -> bool:
    """The line gives a reason, not just an answer: a word that brings in a reason (_REASON), or "answer: how it
    follows" (the part before the colon is not just "Yes" or "Exactly"). A casual phrase ("Plot twist: it goes to zero.") is taken out first, and a
    sentence opening with "So" is what follows from the answer, not why it holds (runs/lecture-plan/prob-ch9/
    videos-L2-checkpoint: "Plot twist: it goes to zero. So the sample mean converges to mu in probability.")."""
    text = line.replace("\u2019", "'")
    for phrase in find_slang(text):
        text = re.sub(re.escape(phrase), "", text, count=1, flags=re.I)
    text = text.strip(" \t,;:.!-\u2014")  # what the phrase left behind ("Plot twist: ...")
    text = " ".join(_LEAD.sub("", s) for s in re.split(r"(?<=[.!?])\s+", text.strip()))
    if _REASON.search(text):
        return True
    head, colon, tail = text.partition(":")
    if not colon:
        return False
    if head.strip(" \t,.!").lower() in _INTERJECTIONS:
        return gives_reason(tail)
    return len(tail.split()) >= 3


def is_question(text: str) -> bool:
    return text.rstrip().rstrip('"\u201d\'').endswith("?")


# Only the predict question pauses the video (animation_agent/ui_manifest.py): a line that tells the viewer to pause
# or take a turn anywhere else asks them to stop where the video goes on, and the writer leaves it unanswered.
_TELLS_PAUSE = re.compile(r"^\W*(?:[A-Z][a-z]+,\s*)?(?:pause|your turn)\b", re.I)


def validate_dialogue(script: DialogueScript, refute: bool | None = None, tone: str = "casual") -> list[str]:
    """validate_script's checks plus the dialogue's tutoring-frame and slang rules
    (research_notes/dialogue-framework.md). Problems name segments and beats the way the prompt does. `refute`: the
    video's instructional sequence stages a wrong idea (True: one is required), stages none (False: none allowed),
    or None (not checked either way). `tone`: casual needs 2 or more of the casual phrases, up to the cap; academic
    (plan/dialogue-tone-plan.md) allows none."""
    problems = validate_script(script, min_words=DIALOGUE_MIN_WORDS, max_words=DIALOGUE_MAX_WORDS)
    if len(script.segments) != 5:
        return problems
    prepare, initiate, deliver1, deliver2, end = script.segments
    names = ["prepare", "initiate", "first deliver", "second deliver", "end"]
    beats = [(name, j, b) for name, seg in zip(names, script.segments) for j, b in enumerate(seg.beats, 1)]

    # every video opens with its goal, so the viewer knows what it is about (plan/instructional-sequences-plan.md)
    if not (prepare.beats and prepare.beats[0].speaker == "explainer" and prepare.beats[0].step == "objective"):
        problems.append("the prepare segment must open with the video's goal: the explainer's objective line "
                        "(speaker \"explainer\", step \"objective\")")

    # Every wrong answer is the peer's, and the explainer's very next line corrects it.
    for k, (name, j, b) in enumerate(beats):
        if not b.misconception:
            continue
        if b.speaker != "peer" or b.step != "answer":
            problems.append(f"{name} beat {j}: only the peer's answer (step \"answer\") can be a misconception")
        if name == "prepare":
            continue  # the hook's wrong intuition is corrected in a deliver segment
        # The correction comes next. One "predict" line may sit between (the viewer guesses before the reveal).
        k2 = k + 2 if k + 1 < len(beats) and beats[k + 1][2].step == "predict" else k + 1
        nxt = beats[k2][2] if k2 < len(beats) else None
        if nxt is None or nxt.speaker != "explainer" or nxt.step != "feedback":
            seg_beats = next(seg.beats for n, seg in zip(names, script.segments) if n == name)
            sequence = " -> ".join(
                f"{b2.speaker} {b2.step}{'*' if b2.misconception else ''}" for b2 in seg_beats
            )
            problems.append(
                f"{name} beat {j} is a misconception, so the next beat (or the one after a predict line) must be "
                f"the explainer's feedback (step \"feedback\") explaining why it is wrong; that segment's beats "
                f"are: {sequence}"
            )
    wrong = [b for seg in script.segments for b in seg.beats if b.misconception]
    if refute is True and not wrong:
        problems.append("this video needs the peer's misconception (misconception true) and its correction")
    if refute is False and wrong:
        problems.append("this video stages no wrong idea: no beat is a misconception")

    predicts = [(name, j, seg) for name, seg in (("first deliver", deliver1), ("second deliver", deliver2))
                for j, b in enumerate(seg.beats, 1) if b.step == "predict"]
    if len(predicts) != 1:
        problems.append(f"the deliver segments need exactly one \"predict\" line, found {len(predicts)}")
    elif predicts[0][1] == len(predicts[0][2].beats):
        problems.append(f"{predicts[0][0]}: the predict line must come before the beat that shows the answer")
    else:
        # the video pauses right after it for the viewer to answer it (the checkpoint: animation_agent/ui_manifest.py)
        name, j, seg = predicts[0]
        ask, reply = seg.beats[j - 1], seg.beats[j]
        if ask.speaker != "peer":
            problems.append(f"{name} beat {j}: the predict line is the peer's question (speaker \"peer\")")
        if not is_question(ask.narration):
            problems.append(f"{name} beat {j}: the predict line is a question: end it with a question mark")
        if reply.speaker != "explainer":
            problems.append(f"{name} beat {j + 1}: the explainer answers the peer's predict question here")
        elif not gives_reason(reply.narration):
            problems.append(f"{name} beat {j + 1}: the video pauses on the peer's question just before this line, so "
                            "it gives the answer AND why it holds: the answer, then the reason (\"..., because ...\", "
                            "\"..., since ...\", or \"answer: how it follows\"); \"so ...\" says what follows from "
                            "the answer, not why it holds")
    if any(b.step == "predict" for seg in (prepare, initiate, end) for b in seg.beats):
        problems.append("predict lines belong in the deliver segments")

    if not any(b.speaker == "peer" and b.step == "question" for seg in (deliver1, deliver2) for b in seg.beats):
        problems.append("in the deliver segments the peer asks at least one question (step \"question\")")
    for name, seg in (("first deliver", deliver1), ("second deliver", deliver2)):
        if {b.speaker for b in seg.beats} != {"explainer", "peer"}:
            problems.append(f"both characters must speak in the {name} segment")

    peer_check = [j for j, b in enumerate(end.beats) if b.speaker == "peer" and b.step == "check"]
    if not peer_check:
        problems.append("the end segment needs the peer restating the idea (speaker \"peer\", step \"check\")")
    elif not any(b.speaker == "explainer" for b in end.beats[peer_check[0] + 1:]):
        problems.append("in the end segment the explainer confirms the peer's restatement, after it")

    run = 1
    for k in range(1, len(beats)):
        run = run + 1 if beats[k][2].speaker == beats[k - 1][2].speaker else 1
        if run == MAX_TURN_BEATS + 1:
            name, j, b = beats[k]
            problems.append(f"{name} beat {j}: the {b.speaker} speaks more than {MAX_TURN_BEATS} beats in a row")

    # every question is answered: the other character speaks next (answering it, or turning it back), and the video
    # never ends on one
    for k, (name, j, b) in enumerate(beats):
        if not is_question(b.narration):
            continue
        if k + 1 == len(beats):
            problems.append(f"{name} beat {j} is a question, and the video ends on it: say it as a statement")
        elif beats[k + 1][2].speaker == b.speaker:
            other = "peer" if b.speaker == "explainer" else "explainer"
            problems.append(f"{name} beat {j} asks a question, so the next line is the {other}'s, answering it; "
                            f"the {b.speaker} speaks again instead ({beats[k + 1][0]} beat {beats[k + 1][1]}): say "
                            "it as a statement, not a question")
    for name, j, b in beats:
        if b.step != "predict" and _TELLS_PAUSE.search(b.narration):
            problems.append(f"{name} beat {j} tells the viewer to pause or take a turn: the video pauses by itself, "
                            "only after the peer's predict question; ask the other character instead")

    slang = [(name, j, b, find_slang(b.narration)) for name, j, b in beats]
    used = sum(len(found) for *_, found in slang)
    cap = max_slang(len(beats))
    if tone == "academic":
        problems += [f"{name} beat {j} says {found[0]!r}: the academic tone takes no casual phrase or slang"
                     for name, j, b, found in slang if found]
        return problems
    if used > cap:
        problems.append(f"{used} slang phrases for {len(beats)} beats; use at most {cap}")
    if used < MIN_SLANG:
        problems.append(f"only {used} slang phrase(s) from the list; use {MIN_SLANG}-{cap}")
    for name, j, b, found in slang:
        if found and b.step in NO_SLANG_STEPS:
            problems.append(f"{name} beat {j} is a \"{b.step}\" line, which takes no slang (found {found})")
        if b.misconception and (cheers := affirming(b.narration)):
            problems.append(f"{name} beat {j} is the wrong idea and says {cheers[0]!r}, which cheers it: use no "
                            "phrase that says it adds up on a wrong answer")
    return problems


def write_script(
    ku: KnowledgeUnit,
    corpus: CourseCorpus,
    *,
    model: str = DEFAULT_MODEL,
    manifest: RunManifest | None = None,
    extra_instruction: str = "",
    level: int | None = None,
    prereq_titles: list[str] | None = None,
    style: Style = "monologue",
    visuals: Visuals = "codegen",
    on_lines_ready: Callable[[Script], None] | None = None,
) -> Script:
    """Writes the 5-segment script for `ku`. With `level` (1-3) the script is written for one student's level on this
    KU (plan/per-student-video-plan.md V1): the level shapes the language, the objective and the second deliver
    segment, and a script the code-side checks reject is rewritten once with the problems fed back. With
    style="dialogue" (which needs a level) it is a DialogueScript spoken by the cast's two characters. Template
    visuals are written as storyboards instead (storyboard.write_storyboard). `on_lines_ready` is called with the
    script as soon as its lines pass the checks: the narration is final from then on, unless a critic asks for a
    rewrite."""
    text_context, image_blocks = gather_source_material(corpus, ku)
    if not text_context:
        raise ScriptValidationError(
            f"KU {ku.id} cites slides that don't resolve in the corpus: {ku.source_refs}"
        )

    schema: type[Script] = Script
    check = validate_script
    if style == "dialogue":
        if level is None:
            raise ValueError("dialogue scripts are written for a level")
        from syllabyte_common.cast import load_cast

        from script_generation_agent.sequence import choose

        cast = load_cast()
        seq = choose(level, ku, has_prereqs=bool(prereq_titles))
        system = dialogue_system_prompt(
            level, prereq_titles, explainer=cast.explainer.name, peer=cast.peer.name, lexicon=lexicon_for_prompt(),
            seq=seq,
        )
        schema, check = DialogueScript, (lambda sc: validate_dialogue(sc, seq.refute))
        stage = f"write_dialogue_l{level}"
    if visuals == "templates":
        raise ValueError("template visuals are written as storyboards (storyboard.write_storyboard), dialogue only")
    else:
        system = SCRIPT_SYSTEM_PROMPT if level is None else level_system_prompt(level, prereq_titles)
        stage = "write_script" if level is None else f"write_script_l{level}"
    # The dialogue has more rules to meet, so one more rewrite.
    attempts = 1 if level is None else 3 if style == "dialogue" else 2
    problems: list[str] = []
    feedback = ""
    for _ in range(attempts):
        prompt = build_script_prompt(ku, text_context)
        if extra_instruction:
            prompt += f"\n\nRevision instructions from a previous review round:\n{extra_instruction}"
        if feedback:
            prompt += f"\n\n{feedback}"

        script = structured(
            schema=schema,
            content=[text_block(prompt), *image_blocks],
            system=system,
            stage=stage,
            ku_id=ku.id,
            model=model,
            # A dialogue has more beats, each with speaker/step fields: 8000 cut some off.
            max_tokens=16000 if style == "dialogue" else 8000,
            manifest=manifest,
        )

        problems = check(script)
        if not problems:
            if on_lines_ready is not None:
                on_lines_ready(script)  # e.g. start the voices while the pictures are drawn
            return script
        print(f"[write_script] {ku.id}: attempt rejected: {'; '.join(problems)}", file=sys.stderr, flush=True)
        feedback = "Your previous attempt was rejected by the automatic checker: " + "; ".join(problems) + ". Fix these."

    raise ScriptValidationError(f"KU {ku.id}: {'; '.join(problems)}")
