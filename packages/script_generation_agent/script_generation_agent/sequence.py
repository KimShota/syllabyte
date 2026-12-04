"""
Which instructional moves a video makes (plan/instructional-sequences-plan.md).

Before this, every video made the same moves (a hook, a confident wrong answer refuted, a worked example, a
restatement) and the levels differed mostly in wording. Now every video OPENS with its goal (so the viewer knows what
it is about), and the viewer's level picks the rest:

  Stage      L1 Foundations                 L2 Core                              L3 Advanced
  Prepare    goal + (prereq) concrete case  goal set in a familiar problem       goal set in a challenge
  Initiate   build intuition                predict an approach                  choose a strategy
  Deliver 1  explain the concept            correct the misconception (if any)   compare approaches / test an assumption
  Deliver 2  fully worked example           partly worked example                concise worked reasoning (2-3 steps)
  End        understanding check            application check                    transfer check

L1 has no confident wrong answer: the peer asks a naive question that is answered at once (novices need the
foundation first: Ding et al. 2021; pre-training, Mayer et al. 2002; worked examples and subgoal labels, Margulieux
et al. 2012). L2 refutes a real misconception with a counterexample and its reason (Muller et al. 2008; McLaren et
al. 2012) and leaves one worked step for the viewer (fading, Renkl et al. 2002). L3 compares approaches or tests an
assumption (Rittle-Johnson & Star 2007), settled by short worked reasoning, never left open (Chen, Kalyuga & Sweller
2015).

The Knowledge Unit's `kind` (concept or procedure), `misconception` and `alternative` (models.KnowledgeUnit) adjust
it: a wrong idea is staged only when the KU has a real one (None, for a KU extracted before the field existed, lets
the writer pick one, as before); a procedure is taught before any problem at L1-L2 (problem-first gives no gain for
procedural fluency: Kapur & Roll); L3 compares with the KU's alternative when it has one. The choice is made here, by
rules, not by the writer, so it can be checked and reported: Sequence.name and .reason say what was picked and why.

Each part (the five CLT-bLM slots) is a list of lines before its build lines (lead) and after them (tail). With
snapshot-led beats (snapshot_beats.py) the build lines between are one per snapshot left; with planned beats
(storyboard.skeleton) they are `fill` lines, or the part's `planned` list as a whole.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

PARTS = ("prepare", "initiate", "deliver_1", "deliver_2", "end")
PHASES = {"prepare": "prepare", "initiate": "initiate", "deliver_1": "deliver", "deliver_2": "deliver", "end": "end"}
LEVEL_NAMES = {1: "Foundations", 2: "Core", 3: "Advanced"}


@dataclass(frozen=True)
class Slot:
    """One line of a part. `takes` says which snapshot it shows: "snap" the next one, "may" the next one when the
    part has one to spare, "wrong" the next one if it is the wrong idea's, "hold" none (the picture stays)."""

    speaker: str
    step: str
    does: str
    takes: str = "snap"
    misconception: bool = False
    move: str = ""  # the learning moment its casual phrase marks (slang.MOVES); "" for no casual phrase


BUILD = "Takes the next step: says what the picture now shows, with its values."


def peer_asks(what: str) -> Slot:
    """The predict line: the peer asks the question this part builds to, and the video pauses right after it, before
    the answer is said or drawn, for the viewer to answer it as the video's quiz question (the checkpoint:
    animation_agent/ui_manifest.py; its multiple-choice form: assessment_agent/video_app_data.py)."""
    return Slot("peer", "predict", f"Asks, in their own words, {what}: a real question with one right answer, which "
                                   "the next line gives. It never states or hints at the answer, and never tells the "
                                   "viewer to pause (the video pauses by itself).", "hold")


def answers(does: str) -> Slot:
    """The line right after the peer's predict question: the explainer answers it, with the reason, and its picture
    shows the answer (plan/checkpoint-answers-plan.md)."""
    return Slot("explainer", "build", f"Answers the peer's question: {does} Says the answer outright, then why it "
                                      "holds (\"..., because ...\", \"..., since ...\", or \"answer: how it follows\"; \"so ...\" "
                                      "is what follows from it, not why): "
                                      "the viewer who answered it in the pause checks their answer and their reason.",
                move="result")
LAST_BUILD = "Completes the idea: states the key fact the picture now shows."


@dataclass(frozen=True)
class Part:
    lead: tuple[Slot, ...]
    tail: tuple[Slot, ...] = ()
    band: tuple[int, int] = (3, 6)  # how many snapshots the part's picture program gives it
    fill: int = 0  # build lines between lead and tail when the beats are planned without snapshots
    build: str = BUILD  # what a build line between lead and tail does
    last: str = LAST_BUILD  # the last build line, in a part with no tail
    planned: tuple[Slot, ...] | None = None  # the part's whole line list for planned beats, when not lead+fill+tail
    program: str = ""  # what the part's snapshots show, for the picture planner
    brief: str = ""  # what the segment does, for the writers and the critic

    def wrong_index(self) -> int | None:
        """Which of the part's snapshots is the wrong idea's (counting the snapshots its lead lines take first),
        or None when the part stages no wrong idea."""
        k = 0
        for s in self.lead:
            if s.takes == "wrong":
                return k
            if s.takes == "snap":
                k += 1
        return None


@dataclass(frozen=True)
class Sequence:
    level: int
    kind: str  # "concept" | "procedure"
    refute: bool  # a peer's confident wrong idea, corrected at once
    compare: bool  # L3: the KU's alternative set beside it
    parts: dict[str, Part] = field(default_factory=dict)
    reason: str = ""
    language: str = ""  # how the lines talk at this level
    check: str = ""  # what the video's quick-check question asks
    critique: str = ""  # what the critic judges this sequence by
    emphasis: str = "balanced"  # what the viewer asked it to stress (EMPHASES; with_emphasis)
    tone: str = "casual"  # how the characters talk (TONES; with_tone). Not in `name`: the pictures are planned alike

    @property
    def name(self) -> str:
        move = {1: "build", 2: "refute" if self.refute else "refine", 3: "compare" if self.compare else "challenge"}
        return f"L{self.level}-{self.kind}-{move[self.level]}" + ("" if self.emphasis == "balanced" else f"+{self.emphasis}")

    def wrong_at(self) -> set[tuple[str, int]]:
        """(part, snapshot index) of every wrong-idea snapshot the program must draw."""
        return {(p, k) for p, part in self.parts.items() if (k := part.wrong_index()) is not None}

    def roles(self) -> dict[str, tuple[list[Slot], list[Slot]]]:
        """Each part's lead and tail lines (snapshot_beats.roles' form)."""
        return {p: (list(part.lead), list(part.tail)) for p, part in self.parts.items()}

    def brief(self, *, explainer: str = "the explainer", peer: str = "the peer") -> str:
        """What each segment does, for a writer's or planner's prompt."""
        lines = [f"This video's sequence ({self.name}):"]
        lines += [f"  - {self.parts[p].brief.format(explainer=explainer, peer=peer)}" for p in PARTS]
        if not self.refute:
            lines.append(f"  - No line states a wrong idea with confidence (no misconception beat): {peer}'s "
                         "questions and partial answers are what the explanation answers.")
        if self.emphasis != "balanced":
            lines.append("  -" + _EMPHASIS_LANGUAGE[self.emphasis] + " The video still OPENS with its goal, in "
                         f"{explainer}'s first line, before any case or definition (live run, 2026-12-03: an intuition "
                         "video opened on its example). Same length target as any video: the emphasis moves time "
                         "between the parts, and the KU's essential result is always stated.")
        return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# The parts
# --------------------------------------------------------------------------

E, P = "explainer", "peer"


def _esc(text: str) -> str:
    """Text from the KU (maths in LaTeX has braces) made safe inside a template that is .format()ed later."""
    return text.replace("{", "{{").replace("}", "}}")


def _end(level: int) -> Part:
    return {
        1: Part((Slot(P, "check", "Restates the one big idea in their own words.", "may"),
                 Slot(E, "check", "Confirms it in one line, saying plainly what the idea means.", "hold")),
                band=(0, 1), program="the one big idea, with everything it needs on screen.",
                brief="END: {peer} restates the one big idea in their own words; {explainer} confirms it, saying "
                      "plainly what it means."),
        2: Part((Slot(P, "check", "Applies the idea to a related case in one line, in their own words.", "may"),
                 Slot(E, "check", "Confirms it, saying which step or reason made it work.", "hold")),
                band=(0, 1), program="the idea applied to a related case, with everything it needs on screen.",
                brief="END: {peer} applies the idea to a related case in one line; {explainer} confirms it and says "
                      "which step or reason made it work."),
        3: Part((Slot(P, "check", "Carries the principle to a new case or condition, in one line.", "may"),
                 Slot(E, "check", "Confirms it, naming what justifies the choice.", "hold")),
                band=(0, 1), program="the principle carried to a new case or condition, with what it needs on screen.",
                brief="END: {peer} carries the principle to a new case or condition (transfer); {explainer} "
                      "confirms it and names what justifies it."),
    }[level]


def _goal(does: str, brief_case: str, case_slot: Slot, recap: bool, program_case: str) -> Part:
    """Prepare: the video opens with its goal (so the viewer knows what it is about), then the case it works on."""
    lead = [Slot(E, "objective", does)]
    if recap:
        lead.append(Slot(E, "build", "Recaps the earlier idea this one builds on, in one plain sentence.", "may"))
    lead.append(case_slot)
    return Part(tuple(lead), band=(1, 3 if recap else 2),
                program="the first is " + program_case + ", under {explainer}'s opening goal"
                        + ("; one may go with the recap of the earlier idea" if recap else "")
                        + "; a last one goes with {peer}'s question about it.",
                brief="PREPARE: {explainer} OPENS the video with its goal in one short sentence, so the viewer knows "
                      "what it is about" + (", then recaps the earlier idea it builds on in one plain sentence"
                                            if recap else "") + "; " + brief_case)


# A beginner's worked example uses the idea on numbers. For a theorem or definition, the slides' worked example is
# often its proof (the CLT's moment generating functions in a probability course, 2026-12-03): a proof is not a
# worked example for a beginner, and it took the second deliver segment and much of the video.
L1_NUMBER_EXAMPLE = (
    "The example USES the idea on numbers to answer one concrete question (for a limit theorem: the chance that the "
    "sum of 30 dice exceeds 120); it is never a proof or derivation at this level. Take the slides' own numeric "
    "example if they have one; otherwise one small case with easy numbers, said as an example (\"say we roll 30 "
    "dice\"), whose steps follow the slides' rule.")


def _parts_l1(kind: str, has_prereqs: bool) -> dict[str, Part]:
    if kind == "procedure":
        prepare = _goal(
            "Opens the video with its goal in one plain sentence: what the method does and what the viewer will be "
            "able to carry out after it.",
            "then {peer} asks the naive question a beginner would ask about doing the task on a small concrete case "
            "(\"why can't we just...?\").",
            Slot(P, "question", "Asks the naive question a beginner would ask about doing the task on a small "
                                "concrete case (\"why can't we just...?\").", "may", move="hook"),
            has_prereqs, "the small concrete case the method will run on")
        initiate = Part(
            (Slot(E, "build", "Answers the naive question at once, on the small case: the idea behind the method, "
                              "in plain words."),
             Slot(P, "question", "Asks what the method's steps are.", "hold"),
             Slot(E, "feedback", "Names the steps in order, each by what it is for (\"three steps: split, sort, "
                                 "merge\").", "may")),
            band=(1, 2),
            program="the idea behind the method on the small case; a second names its steps on the picture.",
            brief="INITIATE: build intuition: {explainer} answers the naive question at once, on the small case, "
                  "in plain words; {peer} asks what the steps are and {explainer} names them in order, each by what "
                  "it is for (subgoal labels).")
        step = "Does the next step, naming what it is for and the values it uses."
        deliver_1 = Part(
            (Slot(E, "build", "Starts the worked example from the slides: names its numbers and does the first "
                              "step, saying what it is for."),
             Slot(P, "question", "Asks why that step comes first.", "hold"),
             Slot(E, "feedback", "Gives the reason, plainly, defining any term as it is used.")),
            fill=2, build=step, last="Finishes this group of steps: says what the picture now shows.",
            program="the worked example from the slides, from its start: the first sets it up and does its first "
                    "step; then one per step. Never wrong=True at this level.",
            brief="First DELIVER: explain the method on the worked example from the slides, from its start, one "
                  "small step per line, each step named by what it is for and each quantity named as it is used. "
                  "{peer} asks why a step comes first; {explainer} gives the reason.")
        deliver_2 = Part(
            (Slot(P, "question", "Asks how the next step goes.", "hold", move="followup"),
             Slot(E, "build", "Does it, naming what it is for and the values it uses.")),
            (peer_asks("what the result of the last step will be"),
             answers("gives the result and the reason it follows.")),
            fill=1, build=step,
            program="the worked example to its end, one per step; the last is its result, which {peer} asks for "
                    "first.",
            brief="Second DELIVER: the FULL worked example to its end, every step shown and named; {peer} asks "
                  "what the last step's result will be (the predict line: the video pauses there for the viewer to "
                  "answer) and {explainer} gives it.")
    else:
        prepare = _goal(
            "Opens the video with its goal in one plain sentence: what it is about and what the viewer will be able "
            "to explain after it.",
            "then {peer} asks the naive question a beginner would ask about a small concrete case (\"why can't we "
            "just...?\").",
            Slot(P, "question", "Asks the naive question a beginner would ask about a small concrete case of the "
                                "idea (\"why can't we just...?\").", "may", move="hook"),
            has_prereqs, "the small concrete case (the slides' simplest one)")
        initiate = Part(
            (Slot(E, "build", "Answers the naive question at once, on the concrete case: the intuition, in plain "
                              "words, before any notation."),
             Slot(P, "question", "Asks what a term the video needs means.", "hold"),
             Slot(E, "feedback", "Gives that term's meaning in one plain clause.", "may")),
            band=(1, 2),
            program="the intuition on the concrete case, before any notation; a second labels the key term the video "
                    "needs.",
            brief="INITIATE: build intuition: {explainer} answers the naive question at once, on the concrete case, "
                  "in plain words before any notation; {peer} asks what a key term means and {explainer} gives it "
                  "in one plain clause (named before it is used).")
        deliver_1 = Part(
            (Slot(E, "build", "Explains the idea on the case, one step at a time: why it works."),
             Slot(P, "question", "Asks a deep question about it (why or how), the kind a beginner would ask.", "hold"),
             Slot(E, "feedback", "Answers with the reason, plainly, defining each term as it is used.")),
            (Slot(E, "build", "States the formal definition or rule and ties it to the case: that is exactly what "
                              "it says."),),
            fill=1, build="Takes the next step from the case toward the formal idea: says what the picture now shows.",
            program="the idea explained on the case, one step per snapshot toward the formal idea; the last writes "
                    "the formal definition or rule beside the case, so the two can be matched. Never wrong=True at "
                    "this level.",
            brief="First DELIVER: explain the concept: step by step from the case to the formal definition or rule, "
                  "tied back to the case (\"that's exactly what the definition says\"). {peer} asks why or how; "
                  "{explainer} answers with the reason.")
        deliver_2 = Part(
            (Slot(E, "build", "Sets up the worked number example: the concrete question the idea answers, its "
                              "numbers, and the steps it will take, in order."),
             Slot(P, "question", "Asks how to do the first step.", "hold", move="followup"),
             Slot(E, "build", "Does the first step, naming what it is for and each quantity as it is used.")),
            (peer_asks("what the result of the last step will be"),
             answers("gives the result and the reason it follows.")),
            fill=1, build="Does the next step, naming what it is for and the values it uses.",
            program=f"{L1_NUMBER_EXAMPLE} The first snapshot sets it up with its numbers, the second does its first "
                    "step, then one per step; the last is its result, which {peer} asks for first.",
            brief="Second DELIVER: a FULL worked example with numbers, one small step per line, each step named by "
                  "what it is for (\"step one: the top row\") and each quantity named as it is used. "
                  + _esc(L1_NUMBER_EXAMPLE) + " {peer} asks how to do the first step; at the end {peer} asks what "
                  "the last result will be (the predict line: the video pauses there) and {explainer} gives it.")
    return {"prepare": prepare, "initiate": initiate, "deliver_1": deliver_1, "deliver_2": deliver_2,
            "end": _end(1)}


def _wrong(refute: bool, misconception: str | None, said: str, plain: str, *, move: str = "commit") -> Slot:
    """The peer's answer: the KU's wrong idea, confidently, when the sequence refutes one; else `plain`."""
    if refute:
        what = f": {misconception.strip()}" if misconception else ""
        return Slot(P, "answer", f"{said}{what}", "wrong", misconception=True, move=move)
    return Slot(P, "answer", plain, "may")


def _predict(refute: bool, misconception: str | None, which: str, *, ask: str, said: str, plain: str,
             what: str, program_ask: str) -> Part:
    """Initiate at L2-L3: the explainer asks for an approach or a strategy, and the peer commits to one (the KU's
    wrong idea when the sequence refutes one: the first deliver segment corrects it at once)."""
    return Part(
        (Slot(E, "question", ask),
         _wrong(refute, misconception, said, plain)),
        band=(2, 2) if refute else (1, 2),
        program="the first sets up " + program_ask + "; the second is {peer}'s " + what
                + (", the wrong idea drawn as a state, snap(..., wrong=True) (a wrong value marked red, the wrong "
                   "order, a red line)" if refute else "") + ".",
        brief="INITIATE: {explainer} asks " + program_ask + "; {peer} commits to " + what
              + (", the common wrong idea" + which + ", said with confidence (misconception true)" if refute
                 else ", with a first reason") + ".")


def _parts_l2(kind: str, refute: bool, misconception: str | None) -> dict[str, Part]:
    which = f" ({_esc(misconception.strip())})" if misconception else ""
    if kind == "procedure":
        prepare = _goal(
            "Opens the video with its goal in one sentence, set in a familiar problem: what the viewer will be able "
            "to carry out.",
            "then {peer} asks how to carry out the method on that familiar problem. No recap of earlier ideas.",
            Slot(P, "question", "Asks how to carry out the method on that familiar problem.", "may", move="hook"),
            False, "the familiar problem")
        initiate = _predict(False, None, "", ask="Asks which steps they would take.", said="",
                            plain="Predicts the steps, roughly, with a reason.", what="predicted steps",
                            program_ask="the question of which steps to take")
        deliver_1 = Part(
            (Slot(E, "feedback", "Says what is right in that plan, names the method's key steps, and starts one "
                                 "worked example from the slides with its first key step."),
             Slot(P, "question", "Asks why that step works.", "hold", move="followup"),
             Slot(E, "feedback", "Gives the reason that step works.")),
            fill=1,
            program="one worked example from the slides, key steps only, taught first: the first does its first key "
                    "step; then one per key step. Never wrong=True here.",
            brief="First DELIVER: {explainer} says what is right in {peer}'s plan, names the key steps (subgoal "
                  "labels) and works ONE example from the slides, key steps only; {peer} asks why a key step works "
                  "and {explainer} gives the reason.")
        if refute:
            lead = (Slot(E, "question", "Asks the peer to do the next key step.", "hold"),
                    _wrong(True, misconception, "Does it the common wrong way, confidently: a real mistake students "
                                                "of this course make", ""),
                    Slot(E, "feedback", "Flags the mistake: says why it fails and what the step really does."))
            program = ("the example's next steps: the first is the common mistake drawn as a state, snap(..., "
                       "wrong=True); the second shows what the step really does; one per step after; the last is a "
                       "step {peer} asks about first.")
            brief = ("Second DELIVER: partly worked: {explainer} asks {peer} to do the next step; {peer} does it the "
                     "common wrong way" + which + ", confidently (misconception true); in the very next line "
                     "{explainer} flags the mistake with the reason it fails and what the step really does. For one "
                     "later step {peer} asks what it gives (the predict line: the video pauses there for the viewer "
                     "to answer) before {explainer} does it.")
        else:
            lead = (Slot(E, "question", "Asks the peer to do the next key step.", "hold"),
                    Slot(P, "answer", "Does it, saying why it works.", "may"),
                    Slot(E, "feedback", "Confirms it and adds what the step is for."))
            program = ("the example's next steps: the first is the step {peer} does; one per step after; the last is "
                       "a step {peer} asks about first. Never wrong=True here.")
            brief = ("Second DELIVER: partly worked: {explainer} asks {peer} to do the next key step; {peer} does it "
                     "and says why; {explainer} confirms and adds what it is for. For one later step {peer} asks "
                     "what it gives (the predict line: the video pauses there for the viewer to answer) before "
                     "{explainer} does it.")
        deliver_2 = Part(
            lead,
            (peer_asks("what the last step gives"),
             answers("does that step, saying why it works.")),
            program=program, brief=brief)
    else:
        prepare = _goal(
            "Opens the video with its goal in one sentence, set in a familiar problem the idea solves: what the "
            "viewer will be able to use or compare.",
            "then {peer} asks how they would solve that familiar problem, as a deep question. No recap of earlier "
            "ideas.",
            Slot(P, "question", "Asks how they would solve that familiar problem, as a deep question (how would "
                                "we...?).", "may", move="hook"),
            False, "the familiar problem")
        initiate = _predict(refute, misconception, which, ask="Asks for a prediction: which approach would work?",
                            said="Predicts the common wrong approach, confidently: a misconception a student of "
                                 "this course really has",
                            plain="Predicts an approach, with a reason: right as far as it goes, missing one part.",
                            what="predicted approach", program_ask="the question of which approach would work")
        if refute:
            first = Slot(E, "feedback", "Says at once why that approach fails, with a counterexample on the picture, "
                                        "and what holds instead: the reason.")
            d1_brief = ("First DELIVER: correct the misconception: in the very next line {explainer} says why "
                        "{peer}'s approach fails, with a counterexample on the picture, and what holds instead; "
                        "then they build to the correct principle.")
            d1_program = ("the first is the counterexample that breaks {peer}'s approach, and what holds instead; "
                          "each one after takes the next step toward the correct principle.")
        else:
            first = Slot(E, "feedback", "Says what is right in that approach and adds what it misses, with the "
                                        "reason.")
            d1_brief = ("First DELIVER: refine the approach: {explainer} says what is right in {peer}'s approach and "
                        "adds what it misses, with the reason; then they build to the key principle. This idea has "
                        "no common wrong idea to stage.")
            d1_program = ("the first adds the part {peer}'s approach misses; each one after takes the next step "
                          "toward the key principle. Never wrong=True: this idea has no common wrong idea to stage.")
        deliver_1 = Part(
            (first,
             Slot(P, "question", "Asks why that is, as a deep question.", "hold"),
             Slot(E, "feedback", "Gives the reason: the principle behind it.")),
            fill=1, last="Completes the idea: states the correct principle.",
            planned=(first,
                     Slot(P, "build", "Takes the next step toward the right idea."),
                     Slot(E, "build", "Completes the idea: states the correct principle.")),
            program=d1_program, brief=d1_brief)
        deliver_2 = Part(
            (Slot(E, "build", "Sets up one worked example from the slides, naming its numbers."),
             Slot(P, "question", "Asks why a key step works.", "hold", move="followup"),
             Slot(E, "feedback", "Gives the reason that step works.")),
            (peer_asks("what the next step gives"),
             answers("does that step, saying why it works.")),
            planned=(Slot(E, "build", "Sets up one worked example from the slides, naming its numbers."),
                     Slot(P, "question", "Asks why a key step works.", "hold", move="followup"),
                     Slot(E, "feedback", "Gives the reason that step works."),
                     peer_asks("what the next step gives"),
                     answers("does that step, saying why it works."),
                     Slot(P, "build", "Ties the result back to the idea, in their own words.")),
            program="one worked example from the slides, key steps only: the first sets it up with its numbers, the "
                    "second shows the key step whose reason the lines give, then one per key step; the last is a "
                    "step {peer} asks about first.",
            brief="Second DELIVER: partly worked: ONE example from the slides, key steps only. {peer} asks why a key "
                  "step works and {explainer} gives the reason; for one step {peer} asks what it gives (the predict "
                  "line: the video pauses there for the viewer to answer) before {explainer} does it.")
    return {"prepare": prepare, "initiate": initiate, "deliver_1": deliver_1, "deliver_2": deliver_2,
            "end": _end(2)}


def _parts_l3(kind: str, refute: bool, misconception: str | None, alternative: str) -> dict[str, Part]:
    which = f" ({_esc(misconception.strip())})" if misconception else ""
    alt = _esc(alternative)  # in text that is .format()ed later; the slots' own text keeps it as it is
    if kind == "procedure":
        prepare = _goal(
            "Opens the video with its goal in one sentence, set in a harder problem or changed condition the method "
            "must handle: what the viewer will be able to judge.",
            "then {peer} presses on that harder problem: how does the method cope? No recap.",
            Slot(P, "question", "Presses on the harder problem: asks how the method copes with it.", "may",
                 move="hook"),
            False, "the harder problem or changed condition")
    else:
        prepare = _goal(
            "Opens the video with its goal in one sentence, set in a challenge (a changed condition or a boundary "
            "case of the idea): what the viewer will be able to judge.",
            "then {peer} presses on the challenge with a deep question. No recap.",
            Slot(P, "question", "Presses on the challenge: asks what happens there, as a deep question.", "may",
                 move="hook"),
            False, "the challenge (the changed condition or boundary case)")
    if alternative:
        initiate = _predict(refute, misconception, which,
                            ask=f"Asks which approach to choose for it: this idea or {alternative}.",
                            said="Chooses one with confidence, for the common wrong reason",
                            plain="Chooses one, with a first reason.", what="choice",
                            program_ask=f"the choice between this idea and {alt}")
        first = Slot(E, "feedback", "Says where each approach works and where it fails on this case, and why: the "
                                    "trade-off.")
        d1_brief = (f"First DELIVER: compare approaches: {{explainer}} says where this idea and {alt} each work and "
                    "fail on the case, and why (the trade-off); {peer} asks a deep follow-up; they build to the "
                    "principle that settles it.")
        d1_program = ("the first shows where each approach works and where it fails on the case; each one after "
                      "takes a step toward the principle that settles it.")
    else:
        initiate = _predict(refute, misconception, which,
                            ask="Asks which way to reason about it: does the idea's usual assumption still hold?",
                            said="Chooses a strategy with confidence, on the common wrong idea",
                            plain="Chooses a strategy, with a first reason.", what="chosen strategy",
                            program_ask="which strategy to use: does the idea's usual assumption still hold?")
        first = Slot(E, "feedback", "Says whether the assumption holds and why, with a counterexample or boundary "
                                    "case on the picture.")
        d1_brief = ("First DELIVER: challenge the assumption: {explainer} says whether it holds and why, with a "
                    "counterexample or boundary case on the picture; {peer} asks a deep follow-up; they build to the "
                    "principle or boundary condition.")
        d1_program = ("the first is the counterexample or boundary case that tests the assumption; each one after "
                      "takes a step toward the principle.")
    deliver_1 = Part(
        (first,
         Slot(P, "question", "Asks a deep follow-up: why it fails there, or what would change it.", "hold"),
         Slot(E, "feedback", "Gives the reason.")),
        fill=1, last="States the principle or boundary condition that settles it.",
        program=d1_program, brief=d1_brief)
    runs = "Runs the method's decisive steps on it, in short." if kind == "procedure" else \
        "Gives the decisive step of the argument on the picture."
    deliver_2 = Part(
        (Slot(P, "question", "Asks how the method runs on it." if kind == "procedure" else "Asks how we can be sure.",
              "hold", move="followup"),
         Slot(E, "build", runs)),
        (peer_asks("what the conclusion will be: the answer to the opening challenge"),
         answers("gives the conclusion that settles the opening challenge, and what justifies it.")),
        band=(2, 5), build="Takes the argument one step further (2-3 steps in all): says what the picture now shows.",
        program="a short worked argument that settles the challenge, 2-3 steps: the first shows the decisive step, "
                "one per step after; the last is the conclusion, which {peer} asks for first. Short, but never "
                "skipped.",
        brief="Second DELIVER: concise worked reasoning, 2-3 key steps (a short argument, a counterexample worked "
              "through, or the comparison checked on the case): never a full walk-through and never skipped. {peer} "
              "asks how we can be sure; then {peer} asks what the conclusion is (the predict line: the video pauses "
              "there for the viewer to answer) and {explainer} gives it.")
    return {"prepare": prepare, "initiate": initiate, "deliver_1": deliver_1, "deliver_2": deliver_2,
            "end": _end(3)}


# --------------------------------------------------------------------------
# By level: language, the quick check, the critic's note
# --------------------------------------------------------------------------

LANGUAGE = {
    1: "Plain, everyday words. Define every technical term the moment it is first used, in the same sentence. One "
       "simple concrete case or analogy, marked as the point (\"this example IS the idea\").",
    2: "The course's terms, with a short gloss the first time a key term appears. No analogy unless it saves time. "
       "No recap of earlier ideas.",
    3: "Precise terms without glossing the basics. Comparative framing: how the idea differs from, or limits, a "
       "naive reading. No recap of earlier ideas.",
}

CHECK = {
    1: "what the idea means: the viewer interprets, identifies or explains it (Remember/Understand)",
    2: "which step or approach is right, and why: the viewer applies the idea or finds the step that fails "
       "(Apply/Analyze)",
    3: "which approach works under a changed condition, and what justifies the choice (Evaluate)",
}

CRITIQUE = {
    1: "a naive question answered at once (never a confident wrong idea), the key term named before it is used, the "
       "intuition before the formal statement and tied back to it, and a FULL worked example with every step named "
       "by what it does (for a concept, an example that uses the idea on numbers; a proof in its place is a fault at "
       "this level). Every technical term is defined on first use",
    2: "{refute} and a worked example with the key steps, one of them left for the viewer before it is shown. The "
       "course's terms with a short gloss, no recap",
    3: "{compare}, settled by SHORT worked reasoning (2-3 steps: a short worked example is expected, not a fault), "
       "ending on transfer to a new case. Precise terms, no recap",
}


def _critique(level: int, refute: bool, compare: bool) -> str:
    return CRITIQUE[level].format(
        refute=("a real misconception voiced by the peer and refuted at once with a counterexample and its reason"
                if refute else "a partial answer refined with the reason (this idea stages no wrong idea, so a "
                               "missing misconception is not a fault)"),
        compare=("a comparison of two approaches with their trade-off" if compare
                 else "a challenge to an assumption or a boundary case"),
    )


def choose(level: int, ku=None, *, has_prereqs: bool = False, emphasis: str = "balanced",
           tone: str = "casual") -> Sequence:
    """The sequence for a viewer at `level` (1-3) on `ku` (a models.KnowledgeUnit, or None for the defaults: a
    concept, its misconception left to the writer, nothing to compare with), stressing `emphasis` (with_emphasis),
    its characters talking in `tone` (with_tone). The rules are the module docstring's."""
    if level not in (1, 2, 3):
        raise ValueError(f"level must be 1, 2 or 3, not {level!r}")
    kind = getattr(ku, "kind", None) or "concept"
    misconception = getattr(ku, "misconception", None)
    alternative = (getattr(ku, "alternative", None) or "").strip()
    refute = level >= 2 and misconception != ""  # None (not known yet): the writer stages a real one, as before
    compare = level == 3 and bool(alternative)
    why = [f"level {level} ({LEVEL_NAMES[level]})", f"{kind}" + ("" if getattr(ku, "kind", None) else " (default)")]
    if level == 1:
        why.append("no wrong idea at Level 1")
    elif refute:
        why.append("the KU's misconception" if misconception else "a misconception the writer picks (none on file)")
    else:
        why.append("the KU has no misconception worth staging")
    if level == 3:
        why.append(f"compared with {alternative}" if compare else "no alternative on file: an assumption challenged")
    if level == 1:
        parts = _parts_l1(kind, has_prereqs)
    elif level == 2:
        parts = _parts_l2(kind, refute, misconception or None)
    else:
        parts = _parts_l3(kind, refute, misconception or None, alternative)
    seq = Sequence(level=level, kind=kind, refute=refute, compare=compare, parts=parts, reason="; ".join(why),
                   language=LANGUAGE[level], check=CHECK[level], critique=_critique(level, refute, compare))
    return with_tone(with_emphasis(seq, emphasis), tone)


# --------------------------------------------------------------------------
# The viewer's explanation emphasis (plan/explanation-emphasis-plan.md D6)
# --------------------------------------------------------------------------
#
# Before a lecture's check the student picks how its videos explain things. The level still picks the moves; the
# emphasis shifts time between them and changes how they are said. It never adds a part, never drops the KU's
# essential result, and keeps the length target (~120 s; up to ~150 s only for content the KU needs: storyboard_plan
# LENGTH_TARGET_WORDS / LENGTH_MAX_WORDS). Balanced is the sequence exactly as before emphasis existed.

EMPHASES = ("intuition", "balanced", "formal")

# A part's (brief, program, extra snapshots) addition, per emphasis. The briefs reach the planner and the writer; the
# programs reach the picture planner; the extra snapshot widens the part's band (and `fill` for planned beats).
_EMPHASIS_PARTS: dict[str, dict[str, tuple[str, str, int]]] = {
    "intuition": {
        "initiate": (
            "MORE INTUITION (the viewer asked for it): a concrete case, picture or analogy carries the idea before "
            "any symbol; the symbol, if any, comes after and is tied to the picture.",
            "Give the intuition one more snapshot: the concrete case or analogy drawn, before any notation.",
            1),
        "deliver_1": (
            "MORE INTUITION: say why the idea works in pictures and plain words first; state the formal rule once, "
            "briefly, and tie each of its symbols to the picture.",
            "One more snapshot for the picture behind the rule, before the rule is written. A series of cases "
            "(n = 1, 5, 30) is one picture drawn again under the same key for each, so the change is what is seen, "
            "and each case's number is in its caption or the axes' title (retitle), not a label that may not fit.",
            1),
        "deliver_2": (
            "MORE INTUITION: the worked example still states the KU's essential equation or step; each step is said "
            "first in words and tied to what the picture shows, with only the symbols the idea needs, and routine "
            "algebra is said in one line, not worked.",
            "Keep the essential equation or step on screen; show what each kept step does to the picture.",
            0),
    },
    "formal": {
        "deliver_1": (
            "MORE FORMAL DETAIL (the viewer asked for it): state the definition or rule precisely, with the course's "
            "notation and its conditions (when it holds, what each symbol ranges over); name a condition that, if "
            "dropped, breaks it.",
            "The definition or rule written in the course's notation, with its conditions beside it.",
            0),
        "deliver_2": (
            "MORE FORMAL DETAIL: show every intermediate step of the worked example with the reason it is allowed "
            "(the rule or condition used); for code, trace the state step by step and name the invariant and the "
            "cost. No step is skipped as obvious.",
            "One more snapshot so each intermediate step gets its own, with the rule that allows it.",
            1),
    },
}

# Level 3's worked reasoning is concise by design (2-3 key steps): formal detail justifies each step there rather
# than adding steps.
_EMPHASIS_L3 = {
    ("formal", "deliver_2"): (
        "MORE FORMAL DETAIL: each step of the reasoning names the rule or condition that allows it, in the course's "
        "notation; for code, the invariant and the cost. Still concise: the key steps only, each one justified.",
        "Each key step with the rule that allows it written beside it.",
        0),
}

_EMPHASIS_LANGUAGE = {
    "intuition": " The viewer asked for MORE INTUITION: plain words and pictures first, every symbol introduced only "
                 "after the idea it names is clear, and an everyday analogy where one fits.",
    "formal": " The viewer asked for MORE FORMAL DETAIL: the course's notation, used precisely and named once; "
              "conditions stated, not implied; each step says which rule allows it.",
}

_EMPHASIS_CRITIQUE = {
    "intuition": "The viewer asked for MORE INTUITION: the idea is carried by a concrete case, picture or analogy "
                 "before any symbol, and symbols are tied to the picture. The KU's essential result (its key equation "
                 "or step) must still be stated: leaving it out is a fault, however clear the intuition.",
    "formal": "The viewer asked for MORE FORMAL DETAIL: the definition or rule stated precisely with its conditions, "
              "and every intermediate step shown with the rule that allows it (for code: a trace, the invariant, the "
              "cost). Skipping a step as obvious is a fault. The intuition still comes first, briefly.",
}

LENGTH_RUBRIC = ("Length: about two minutes (about 290 words) is the target; up to about 150 seconds (about 360 "
                 "words) is right only when the extra lines carry content the KU needs at this level and emphasis "
                 "(a step, a condition, a trace). Extra lines that repeat, banter or recap are padding: a fault.")


def with_emphasis(seq: Sequence, emphasis: str) -> Sequence:
    """`seq` adjusted for the viewer's explanation emphasis. Balanced hands back `seq` itself, unchanged."""
    if emphasis not in EMPHASES:
        raise ValueError(f"emphasis must be one of {', '.join(EMPHASES)}, not {emphasis!r}")
    if emphasis == "balanced":
        return seq
    parts = dict(seq.parts)
    for name, change in _EMPHASIS_PARTS[emphasis].items():
        brief, program, extra = _EMPHASIS_L3.get((emphasis, name), change) if seq.level == 3 else change
        part = parts[name]
        if part.wrong_index() is not None:
            # a part that stages the wrong idea ends on it, corrected at once in the next part: an extra snapshot here
            # would put a line between the wrong idea and its correction (live run, 2026-12-03)
            extra = 0
        parts[name] = replace(
            part,
            brief=f"{part.brief} {_esc(brief)}",
            program=f"{part.program} {_esc(program)}".strip(),
            band=(part.band[0], part.band[1] + extra),
            fill=part.fill + extra,
        )
    return replace(seq, parts=parts, emphasis=emphasis, reason=f"{seq.reason}; the viewer asked for {emphasis}",
                   language=seq.language + _EMPHASIS_LANGUAGE[emphasis],
                   critique=f"{seq.critique}. {_EMPHASIS_CRITIQUE[emphasis]} {LENGTH_RUBRIC}")


# --------------------------------------------------------------------------
# The viewer's dialogue tone (plan/dialogue-tone-plan.md)
#
# Casual is the dialogue as it was: Gen-Z students, with casual phrases from slang.json in the lines the plan marks.
# Academic keeps everything else (the parts, the misconception, the predict line, the pictures, the length) and
# changes how the lines are said: no casual phrases, no jokes. Only the writer and the critic see it; the pictures are
# planned as for casual (storyboard_plan step 3; storyboard.no_phrases takes the phrase slots out of the line plan).
# --------------------------------------------------------------------------

TONES = ("casual", "academic")

_ACADEMIC_LANGUAGE = (" The viewer asked for an ACADEMIC, STRAIGHTFORWARD dialogue: clear, professional lines, as a "
                      "lecturer and a serious student would talk in office hours. No slang, no casual phrases, no jokes.")
_ACADEMIC_CRITIQUE = ("The viewer asked for an academic, straightforward dialogue: any slang, casual phrase or joke is "
                      "an issue under learner_appropriateness; plain, professional, friendly wording is right, and is "
                      "not a fault for lacking casual phrases.")


def with_tone(seq: Sequence, tone: str) -> Sequence:
    """`seq` for the viewer's dialogue tone. Casual hands back `seq` itself, unchanged."""
    if tone not in TONES:
        raise ValueError(f"tone must be one of {', '.join(TONES)}, not {tone!r}")
    if tone == "casual":
        return seq
    return replace(seq, tone=tone, reason=f"{seq.reason}; academic tone", language=seq.language + _ACADEMIC_LANGUAGE,
                   critique=f"{seq.critique}. {_ACADEMIC_CRITIQUE}")


def as_sequence(seq_or_level, has_prereqs: bool = False) -> Sequence:
    """A Sequence as it is, or the default one for a level."""
    return seq_or_level if isinstance(seq_or_level, Sequence) else choose(int(seq_or_level), has_prereqs=has_prereqs)


# --------------------------------------------------------------------------
# A part's lines, from its snapshots
# --------------------------------------------------------------------------


def part_lines(snaps: list[dict], part: Part) -> list[tuple[Slot, str | None]]:
    """The part's lines, each with the name of the snapshot it shows (None: the picture stays): the lead lines, one
    build line per snapshot they and the tail leave, then the tail."""
    lead, tail = list(part.lead), list(part.tail)
    queue = list(snaps)
    tail_need = sum(1 for s in tail if s.takes == "snap")
    out: list[tuple[Slot, str | None]] = []
    for k, slot in enumerate(lead):
        later = sum(1 for s in lead[k + 1:] if s.takes == "snap") + tail_need
        take = (slot.takes == "snap" and len(queue) > tail_need
                or slot.takes == "may" and len(queue) > later
                or slot.takes == "wrong" and bool(queue) and bool(queue[0].get("wrong")) and len(queue) > later)
        out.append((slot, queue.pop(0)["name"] if take else None))
    # the tail's snapshots come off the end: a "snap" always, a "may" when one is left past the build lines' turn
    ends: list[str | None] = []
    for slot in reversed(tail):
        take = slot.takes == "snap" and queue or slot.takes == "may" and len(queue) > 0
        ends.insert(0, queue.pop()["name"] if take else None)
    # the build lines between, one per snapshot left, taking turns so the last hands over to the tail's first
    last = (P if tail[0].speaker == E else E) if tail else E
    other = {P: E, E: P}
    speakers: list[str] = []
    for _ in queue:
        speakers.insert(0, last if not speakers else other[speakers[0]])
    # a question is answered by the other character (validate_dialogue): after a lead that ends on one, the build
    # lines start with the other character and take turns from there, even if the last then speaks before the tail's
    # first in the same voice
    asked = lead[-1].speaker if lead and lead[-1].step in ("question", "predict") else None
    if asked and speakers and speakers[0] == asked:
        speakers = [other[asked] if k % 2 == 0 else asked for k in range(len(speakers))]
    for j, (s, speaker) in enumerate(zip(queue, speakers)):
        does = part.last if j == len(queue) - 1 and not tail and speaker == E else part.build
        out.append((Slot(speaker, "build", does), s["name"]))
    out += list(zip(tail, ends))
    return out


def planned_lines(part: Part) -> list[Slot]:
    """The part's lines when the beats are planned without snapshots: `planned` as it is, else the lead, `fill`
    build lines and the tail, laid out as part_lines would lay out a picture with that many steps."""
    if part.planned is not None:
        return list(part.planned)
    n = sum(1 for s in part.lead + part.tail if s.takes in ("snap", "may")) + part.fill
    wrong = part.wrong_index()
    snaps = [{"name": f"s{k}", "wrong": k == wrong} for k in range(n + (1 if wrong is not None else 0))]
    return [slot for slot, _ in part_lines(snaps, part)]


__all__ = ["BUILD", "EMPHASES", "LAST_BUILD", "LENGTH_RUBRIC", "LEVEL_NAMES", "PARTS", "PHASES", "Part", "Sequence",
           "Slot", "TONES", "answers", "as_sequence", "choose", "part_lines", "peer_asks", "planned_lines", "with_emphasis",
           "with_tone"]
