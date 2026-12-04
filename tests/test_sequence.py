"""The instructional sequences (plan/instructional-sequences-plan.md, script_generation_agent/sequence.py): which one a
viewer's level and a Knowledge Unit get, and that each one's lines, band and checks agree. No LLM calls."""

from __future__ import annotations

import itertools
import json

import pytest

from assessment_agent.video_app_data import checkpoint_focus
from script_generation_agent import snapshot_beats as sb
from script_generation_agent import storyboard
from script_generation_agent.prompts import level_brief
from script_generation_agent.sequence import PARTS, choose
from syllabyte_common.models import KnowledgeUnit
from test_storyboard import KU


def _ku(**fields) -> KnowledgeUnit:
    return KU.model_copy(update=fields)


# every KU shape the selector reads: kind unknown or set, misconception unknown / none / one, alternative or not
KUS = {
    "old": _ku(),
    "concept-none": _ku(kind="concept", misconception="", alternative=""),
    "concept-wrong": _ku(kind="concept", misconception="a sum of infinitely many terms is always infinite",
                         alternative="a finite sum"),
    "procedure-none": _ku(kind="procedure", misconception="", alternative="binary search"),
    "procedure-wrong": _ku(kind="procedure", misconception="you can jump to {the} target", alternative=""),
}

# level, KU -> the sequence's name
NAMES = {
    (1, "old"): "L1-concept-build", (1, "concept-none"): "L1-concept-build", (1, "concept-wrong"): "L1-concept-build",
    (1, "procedure-none"): "L1-procedure-build", (1, "procedure-wrong"): "L1-procedure-build",
    (2, "old"): "L2-concept-refute", (2, "concept-none"): "L2-concept-refine",
    (2, "concept-wrong"): "L2-concept-refute", (2, "procedure-none"): "L2-procedure-refine",
    (2, "procedure-wrong"): "L2-procedure-refute",
    (3, "old"): "L3-concept-challenge", (3, "concept-none"): "L3-concept-challenge",
    (3, "concept-wrong"): "L3-concept-compare", (3, "procedure-none"): "L3-procedure-compare",
    (3, "procedure-wrong"): "L3-procedure-challenge",
}

CASES = list(itertools.product((1, 2, 3), KUS))


@pytest.mark.parametrize("level,ku", CASES)
def test_the_selector_follows_the_rule_table(level, ku):
    seq = choose(level, KUS[ku])
    assert seq.name == NAMES[level, ku] and seq.reason.startswith(f"level {level}")
    # Level 1 never stages a confident wrong idea (D1); above it, only when the KU has one or it is not known yet
    assert seq.refute == (level > 1 and KUS[ku].misconception != "")
    assert bool(seq.wrong_at()) == seq.refute


@pytest.mark.parametrize("level,ku", CASES)
def test_every_sequence_opens_with_its_goal_and_ends_on_a_check(level, ku):
    for has_prereqs in (False, True):
        seq = choose(level, KUS[ku], has_prereqs=has_prereqs)
        plan = storyboard.skeleton(seq, has_prereqs=has_prereqs)
        assert [sp.key for sp in plan] == list(PARTS)
        assert (plan[0].beats[0].speaker, plan[0].beats[0].step) == ("explainer", "objective")
        assert [(b.speaker, b.step) for b in plan[-1].beats] == [("peer", "check"), ("explainer", "check")]
        wrong = [b for sp in plan for b in sp.beats if b.misconception]
        assert len(wrong) == int(seq.refute) and all(b.speaker == "peer" for b in wrong)
        assert sum(b.step == "predict" for sp in plan for b in sp.beats) == 1  # the one pause for the viewer
        # the pause is the peer's question, answered by the explainer's very next line, which shows the answer
        sp, k = next((sp, k) for sp in plan for k, b in enumerate(sp.beats) if b.step == "predict")
        assert sp.phase == "deliver" and sp.beats[k].speaker == "peer" and k + 1 < len(sp.beats)
        assert (sp.beats[k + 1].speaker, sp.beats[k + 1].step) == ("explainer", "build")
        assert 150 <= sum(b.words[0] + b.words[1] for sp in plan for b in sp.beats) / 2 <= 230  # ~2 minutes


@pytest.mark.parametrize("level,ku", CASES)
def test_a_program_at_the_bottom_of_each_band_passes_and_gets_a_line_per_snapshot(level, ku):
    seq = choose(level, KUS[ku])
    snaps, k = [], 0
    for p in PARTS:
        lo = seq.parts[p].band[0]
        for i in range(lo):
            snaps.append({"name": f"s{k}", "caption": "c", "part": p, "wrong": (p, i) in seq.wrong_at(), "views": {}})
            k += 1
    assert sb.band_problems(snaps, seq) == []
    plan, shown, log = sb.build_beats(snaps, seq)
    assert log == [] and [n for seg in shown for n in seg if n] == [s["name"] for s in snaps]
    for sp, names in zip(plan, shown):
        for beat, name in zip(sp.beats, names):
            if name and next(s for s in snaps if s["name"] == name)["wrong"]:
                assert beat.misconception  # the wrong-idea snapshot lands on the wrong-idea line


@pytest.mark.parametrize("level,ku", CASES)
def test_the_prompts_take_any_misconception_text(level, ku):
    seq = choose(level, KUS[ku])
    text = seq.brief(explainer="Peter", peer="Stewie") + level_brief(seq, "", explainer="Peter", peer="Stewie")
    assert "{" not in text.replace("{the}", "")  # braces in a KU's text reach the prompt as written
    if ku == "procedure-wrong" and seq.refute:
        assert "jump to {the} target" in seq.brief()
    program = sb.program_system_prompt(seq, ["Earlier idea"] if level == 1 else [], explainer="Peter", peer="Stewie")
    assert "OPENS the video with its goal" in program and sb.program_parts(seq, explainer="Peter", peer="Stewie") in program
    if ku == "procedure-wrong" and seq.refute:
        assert "jump to {the} target" in program


def test_level_one_has_a_recap_line_only_with_a_prerequisite():
    without, with_ = (storyboard.skeleton(choose(1, KU, has_prereqs=h), has_prereqs=h) for h in (False, True))
    assert len(with_[0].beats) == len(without[0].beats) + 1


def test_a_bad_level_is_refused():
    with pytest.raises(ValueError):
        choose(4, KU)


def test_a_knowledge_unit_saved_before_the_new_fields_still_loads():
    old = json.loads(KU.model_dump_json(exclude={"kind", "misconception", "alternative"}))
    ku = KnowledgeUnit.model_validate(old)
    assert (ku.kind, ku.misconception, ku.alternative) == (None, None, None)
    assert choose(2, ku).refute  # unknown: the writer still stages one, as before


def test_the_quick_check_is_worded_for_the_level():
    assert checkpoint_focus(KU, None) == ""
    assert "Remember/Understand" in checkpoint_focus(KU, 1) and "Apply/Analyze" in checkpoint_focus(KU, 2)
    assert "changed condition" in checkpoint_focus(KU, 3)
    wrong = KUS["concept-wrong"]
    assert "common misconception: a sum of infinitely many terms" in checkpoint_focus(wrong, 2)
    assert "misconception" not in checkpoint_focus(KUS["concept-none"], 2)


def test_a_beginners_worked_example_uses_the_idea_on_numbers_not_a_proof():
    seq = choose(1, KUS["concept-wrong"])
    for text in (seq.brief(), seq.parts["deliver_2"].program, seq.critique):
        assert "proof" in text and "numbers" in text
    assert "never a proof" in level_brief(seq, "", explainer="Peter", peer="Stewie")
    assert "never a proof" not in choose(2, KUS["concept-wrong"]).brief()  # Levels 2-3 may reason it through


# ---- the viewer's explanation emphasis (plan/explanation-emphasis-plan.md D6) --------------------------------------

EMPHASIS_CASES = list(itertools.product((1, 2, 3), KUS, ("intuition", "formal")))


@pytest.mark.parametrize("level,ku", CASES)
def test_balanced_is_the_sequence_as_it_was(level, ku):
    plain = choose(level, KUS[ku])
    assert choose(level, KUS[ku], emphasis="balanced") == plain and plain.emphasis == "balanced"
    assert "MORE INTUITION" not in plain.brief() and "MORE FORMAL" not in plain.brief() and "Length:" not in plain.critique


@pytest.mark.parametrize("level,ku,emphasis", EMPHASIS_CASES)
def test_an_emphasis_keeps_the_sequences_shape(level, ku, emphasis):
    seq = choose(level, KUS[ku], emphasis=emphasis)
    plain = choose(level, KUS[ku])
    assert seq.name == f"{plain.name}+{emphasis}" and seq.reason.endswith(f"the viewer asked for {emphasis}")
    assert (seq.refute, seq.compare, seq.wrong_at()) == (plain.refute, plain.compare, plain.wrong_at())
    for has_prereqs in (False, True):
        plan = storyboard.skeleton(choose(level, KUS[ku], has_prereqs=has_prereqs, emphasis=emphasis), has_prereqs=has_prereqs)
        assert [sp.key for sp in plan] == list(PARTS)
        assert (plan[0].beats[0].speaker, plan[0].beats[0].step) == ("explainer", "objective")
        assert [(b.speaker, b.step) for b in plan[-1].beats] == [("peer", "check"), ("explainer", "check")]
        assert sum(b.step == "predict" for sp in plan for b in sp.beats) == 1
        # still about two minutes: the emphasis moves time between parts, at most a beat more
        assert 150 <= sum(b.words[0] + b.words[1] for sp in plan for b in sp.beats) / 2 <= 250


@pytest.mark.parametrize("level,ku,emphasis", EMPHASIS_CASES)
def test_an_emphasis_program_at_the_bottom_of_each_band_still_passes(level, ku, emphasis):
    seq = choose(level, KUS[ku], emphasis=emphasis)
    snaps, k = [], 0
    for p in PARTS:
        for i in range(seq.parts[p].band[0]):
            snaps.append({"name": f"s{k}", "caption": "c", "part": p, "wrong": (p, i) in seq.wrong_at(), "views": {}})
            k += 1
    assert sb.band_problems(snaps, seq) == []
    _, shown, log = sb.build_beats(snaps, seq)
    assert log == [] and [n for seg in shown for n in seg if n] == [s["name"] for s in snaps]


@pytest.mark.parametrize("level,ku,emphasis", EMPHASIS_CASES)
def test_an_emphasis_reaches_every_prompt_and_the_critic(level, ku, emphasis):
    seq = choose(level, KUS[ku], emphasis=emphasis)
    said = {"intuition": "MORE INTUITION", "formal": "MORE FORMAL DETAIL"}[emphasis]
    text = seq.brief(explainer="Peter", peer="Stewie") + level_brief(seq, "", explainer="Peter", peer="Stewie")
    assert said in text and "{" not in text.replace("{the}", "")
    assert "still OPENS with its goal, in Peter's first line" in seq.brief(explainer="Peter", peer="Stewie")
    assert said in sb.program_system_prompt(seq, [], explainer="Peter", peer="Stewie")
    assert said in seq.critique
    assert ("essential result" if emphasis == "intuition" else "Skipping a step") in seq.critique
    assert "Length: about two minutes" in seq.critique and "padding" in seq.critique


def test_intuition_widens_the_intuition_and_formal_the_worked_steps():
    plain, intuition, formal = (choose(2, KUS["concept-none"], emphasis=e) for e in ("balanced", "intuition", "formal"))
    assert intuition.parts["initiate"].band[1] == plain.parts["initiate"].band[1] + 1
    assert intuition.parts["deliver_1"].band[1] == plain.parts["deliver_1"].band[1] + 1
    assert intuition.parts["deliver_2"].band == plain.parts["deliver_2"].band
    # a part that ends on the wrong idea gets no extra snapshot (its correction must come next); the next part does
    wrong_plain, wrong_intuition = choose(2, KUS["concept-wrong"]), choose(2, KUS["concept-wrong"], emphasis="intuition")
    assert wrong_intuition.parts["initiate"].band == wrong_plain.parts["initiate"].band
    assert wrong_intuition.parts["deliver_1"].band[1] == wrong_plain.parts["deliver_1"].band[1] + 1
    assert "MORE INTUITION" in wrong_intuition.parts["initiate"].brief
    assert formal.parts["deliver_2"].band[1] == plain.parts["deliver_2"].band[1] + 1
    assert formal.parts["initiate"] == plain.parts["initiate"] and formal.parts["end"] == plain.parts["end"]
    assert "essential equation or step" in intuition.parts["deliver_2"].brief


def test_formal_detail_at_level_three_justifies_steps_rather_than_adding_them():
    plain, formal = choose(3, KUS["concept-wrong"]), choose(3, KUS["concept-wrong"], emphasis="formal")
    assert formal.parts["deliver_2"].band == plain.parts["deliver_2"].band
    assert "Still concise" in formal.parts["deliver_2"].brief and "No step is skipped" not in formal.parts["deliver_2"].brief


def test_an_unknown_emphasis_is_refused():
    with pytest.raises(ValueError, match="emphasis"):
        choose(2, emphasis="visual")


@pytest.mark.parametrize("level,ku,emphasis", list(itertools.product((1, 2, 3), KUS, ("balanced", "intuition", "formal"))))
def test_at_the_top_of_each_band_the_wrong_idea_is_still_corrected_at_once(level, ku, emphasis):
    # the live run of 2026-12-03: intuition's extra snapshot in a part that ends on the wrong idea put a build line
    # between it and its correction, which the line check refuses
    seq = choose(level, KUS[ku], emphasis=emphasis)
    snaps, k = [], 0
    for p in PARTS:
        for i in range(seq.parts[p].band[1]):
            snaps.append({"name": f"s{k}", "caption": "c", "part": p, "wrong": (p, i) in seq.wrong_at(), "views": {}})
            k += 1
    plan, _, _ = sb.build_beats(snaps, seq)
    for planned in (plan, storyboard.skeleton(seq)):
        beats = [b for sp in planned for b in sp.beats]
        for i, b in enumerate(beats):
            if b.misconception:
                after = [x for x in beats[i + 1:] if x.step != "predict"][0]
                assert (after.speaker, after.step) == ("explainer", "feedback"), f"{seq.name}: {b.step} then {after.step}"


@pytest.mark.parametrize("level,ku", [(2, "concept-wrong"), (2, "procedure-wrong"), (3, "concept-wrong")])
@pytest.mark.parametrize("extra_at", ["before", "after", "both"])
def test_an_overfull_wrong_idea_part_keeps_the_wrong_snapshot(level, ku, extra_at):
    # the live run of 2026-12-03: initiate came with 3 snapshots for 2, the wrong idea's in the middle; passing it
    # over left a build line between the peer's answer and the correction
    seq = choose(level, KUS[ku])
    snaps, k = [], 0
    for p in PARTS:
        part = seq.parts[p]
        n, w = part.band[1], part.wrong_index()
        names = [f"s{k + i}" for i in range(n + (2 if w is not None and extra_at == "both" else 1 if w is not None else 0))]
        wrong_pos = None if w is None else (w + 1 if extra_at in ("before", "both") else w)
        for i, name in enumerate(names):
            snaps.append({"name": name, "caption": "c", "part": p, "wrong": i == wrong_pos, "views": {}})
        k += len(names)
    plan, shown, _ = sb.build_beats(snaps, seq)
    wrong_names = {s["name"] for s in snaps if s["wrong"]}
    assert wrong_names <= {n for seg in shown for n in seg if n}, "the wrong idea's snapshot was passed over"
    beats = [b for sp in plan for b in sp.beats]
    for i, b in enumerate(beats):
        if b.misconception:
            after = [x for x in beats[i + 1:] if x.step != "predict"][0]
            assert (after.speaker, after.step) == ("explainer", "feedback")


def test_every_question_is_answered_by_the_other_character_in_every_layout():
    """validate_dialogue sends back a question the same character follows (plan/checkpoint-answers-plan.md), so no
    sequence may lay one out: at Level 1 a picture with four steps once gave the peer's opening question to the peer's
    own build line."""
    from types import SimpleNamespace as NS

    from script_generation_agent.script_writer import MAX_TURN_BEATS
    from script_generation_agent.sequence import PARTS, choose, part_lines

    for kind in ("concept", "procedure", "proof"):
        for misconception, alternative in ((None, ""), ("", ""), ("a wrong idea", "another method")):
            for level in (1, 2, 3):
                for prereqs in (False, True):
                    for emphasis in ("intuition", "balanced", "formal"):
                        seq = choose(level, NS(kind=kind, misconception=misconception, alternative=alternative),
                                     has_prereqs=prereqs, emphasis=emphasis)
                        for n in range(9):
                            lines = [slot for p in PARTS for slot, _ in part_lines(
                                [{"name": f"s{i}", "wrong": i == 0} for i in range(n)], seq.parts[p])]
                            where = f"{seq.name}, {n} steps"
                            assert lines[-1].step not in ("question", "predict"), where
                            run = 1
                            for a, b in zip(lines, lines[1:]):
                                assert not (a.step in ("question", "predict") and a.speaker == b.speaker), where
                                run = run + 1 if a.speaker == b.speaker else 1
                                assert run <= MAX_TURN_BEATS, where


def test_the_answer_after_the_pause_is_asked_for_its_reason():
    from script_generation_agent.sequence import answers
    assert "then why it holds" in answers("gives the result.").does
