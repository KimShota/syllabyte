"""Plan, then write: the storyboard in two calls (storyboard_plan.py). No LLM calls: the calls are faked."""

from __future__ import annotations

from script_generation_agent import storyboard, storyboard_plan
from script_generation_agent.picture_plan import PicturePlan
from script_generation_agent.storyboard_example import SEGMENT_KEYS
from script_generation_agent.storyboard_modules import MODULES
from test_storyboard import KU, REFS

TABLE = MODULES["table"].example
PICTURE = PicturePlan(family="code_trace", also=[], reason="a loop traced row by row")


def plan_board(plan, ex=TABLE, **change):
    data = {"title": ex["title"], "colour_key": ex["colour_key"]}
    for key in SEGMENT_KEYS:
        seg = {"source_refs": REFS, "sketches": []}
        for field, draw, line in ex[key]:
            seg[field] = {"draw": list(change.get(field + "@" + key, draw)), "point": line.format(peer="Stewie")}
        data[key] = seg
    return storyboard_plan.plan_model(plan).model_validate(data)


def lines_board(plan, ex=TABLE, prefix=""):
    data = {}
    for key in SEGMENT_KEYS:
        seg = {"source_refs": REFS}
        for field, _, line in ex[key]:
            seg[field] = {"narration": prefix + line.format(peer="Stewie")}
        data[key] = seg
    return storyboard_plan.lines_model(plan).model_validate(data)


def _run(monkeypatch, answers, **kw_write):
    seen = []

    def fake(**kw):
        seen.append((kw["stage"], kw["content"][0]["text"], kw["system"]))
        answer = answers[kw["stage"].rsplit("_l", 1)[0] if kw["stage"].startswith("storyboard_") else kw["stage"]]
        return answer.pop(0) if isinstance(answer, list) else answer

    monkeypatch.setattr(storyboard_plan, "structured", fake)
    monkeypatch.setattr(storyboard, "structured", fake)
    monkeypatch.setattr("script_generation_agent.script_writer.gather_source_material", lambda c, k: ("slides", []))
    monkeypatch.setenv("SYLLABYTE_STORYBOARD", "plan")
    ready = []
    script = storyboard.write_storyboard(KU, None, level=2, picture=PICTURE, example=None, on_lines_ready=ready.append,
                                         **kw_write)
    return script, seen, ready


def test_the_picture_is_planned_then_the_lines_are_written_to_it(monkeypatch):
    monkeypatch.setenv("SYLLABYTE_PICTURES", "templates")  # the template path, kept as the way back
    plan = storyboard.skeleton(2)
    script, seen, ready = _run(monkeypatch, {
        "storyboard_plan": plan_board(plan),
        "storyboard_write": lines_board(plan),
        "storyboard_lines": storyboard._LineFixes(fixes=[]),
    })
    stages = [s for s, _, _ in seen]
    assert stages == ["storyboard_plan_l2", "storyboard_write_l2", "storyboard_lines"] and len(ready) == 1
    plan_prompt, plan_system = seen[0][1], seen[0][2]
    assert "Plan the pictures" in plan_prompt and "`point`" in plan_system and "Casual phrases" not in plan_system
    assert "Drawing this kind of picture (table)" in plan_system  # the kind's module reaches the planner
    write_prompt, write_system = seen[1][1], seen[1][2]
    assert "picture: A table, 3 rows by 3 columns" in write_prompt  # computed from the planned calls
    assert "point: You'll be able to trace a loop by hand" in write_prompt  # the goal opens the video
    assert "Casual phrases" in write_system and "Template(" not in write_system  # the writer writes lines only
    assert script.segments[2].beats[0].draw == ["t.clear()", "t.fill(row=0, col=2, value=4)"]
    assert script.segments[2].beats[0].narration.startswith("No: total equals total plus x")
    assert script.segments[0].beats[0].visual.startswith("A table, 3 rows by 3 columns")


def test_lines_the_dialogue_checks_reject_are_written_once_more(monkeypatch):
    monkeypatch.setenv("SYLLABYTE_BEATS", "planned")  # written for the beats the planner places
    plan = storyboard.skeleton(2)
    long = lines_board(plan)
    long.deliver_1.b1_explainer_feedback.narration = "word " * 60
    script, seen, _ = _run(monkeypatch, {
        "storyboard_plan": plan_board(plan),
        "storyboard_write": [long, lines_board(plan)],
        "storyboard_lines": storyboard._LineFixes(fixes=[]),
    })
    writes = [t for s, t, _ in seen if s == "storyboard_write_l2"]
    assert len(writes) == 2 and "rejected by the automatic checker" in writes[1]
    assert "word word" not in script.segments[2].beats[0].narration


def _first_stage(monkeypatch) -> list[str]:
    stages = []

    def fake(**kw):
        stages.append(kw["stage"])
        raise RuntimeError("stop after the first call")

    monkeypatch.setattr(storyboard, "structured", fake)
    monkeypatch.setattr(storyboard_plan, "structured", fake)
    monkeypatch.setattr("script_generation_agent.snapshot_beats.structured", fake)
    monkeypatch.setattr("script_generation_agent.script_writer.gather_source_material", lambda c, k: ("slides", []))
    try:
        storyboard.write_storyboard(KU, None, level=2, picture=PICTURE, example=None)
    except RuntimeError:
        pass
    return stages


def test_plan_then_write_is_the_default_and_one_call_can_be_chosen(monkeypatch):
    monkeypatch.delenv("SYLLABYTE_STORYBOARD", raising=False)
    monkeypatch.delenv("SYLLABYTE_BEATS", raising=False)
    assert _first_stage(monkeypatch) == ["storyboard_program_l2"]  # a program, its snapshots then the beats
    monkeypatch.setenv("SYLLABYTE_BEATS", "planned")
    assert _first_stage(monkeypatch) == ["storyboard_plan_l2"]
    monkeypatch.setenv("SYLLABYTE_STORYBOARD", "one_call")
    assert _first_stage(monkeypatch) == ["storyboard_l2"]


def test_each_call_sees_its_kind_of_example():
    plan_ex = storyboard_plan.planner_example(2, "code_trace", explainer="Peter", peer="Stewie")
    write_ex = storyboard_plan.write_example(2, "code_trace", explainer="Peter", peer="Stewie")
    assert "draw: ['t.clear()', 't.fill(row=0, col=2, value=4)']" in plan_ex  # the planner sees calls and points
    assert "point: You'll be able to trace a loop" in plan_ex and "narration" not in plan_ex
    assert 'row 0, column "total" is filled with 4' in write_ex  # the writer sees what they draw, not the calls
    assert "line: You'll be able to trace a loop by hand" in write_ex and "draw:" not in write_ex
    assert "Linear search" in storyboard_plan.write_example(2, "array_bars", explainer="P", peer="S")


def test_a_note_is_judged_against_the_line_not_the_planners_point():
    segments = [[['t = Table(columns=["i", "x"], rows=[[1, 4]])', 't.note(text="total is four")']]]
    assert storyboard.drop_echoes(segments, [["So the total is four after one pass."]])[0][0] == [segments[0][0][0]]
    assert storyboard.drop_echoes(segments, [["One pass in, and x was four."]]) == segments


def test_a_program_draws_the_picture_unless_the_templates_are_asked_for(monkeypatch):
    from script_generation_agent.storyboard_plan import pictures_mode

    monkeypatch.delenv("SYLLABYTE_PICTURES", raising=False)
    assert pictures_mode() == "grammar"
    monkeypatch.setenv("SYLLABYTE_PICTURES", "templates")
    assert pictures_mode() == "templates"
    monkeypatch.setenv("SYLLABYTE_PICTURES", "grammar")
    assert pictures_mode() == "grammar"


# ---- a script too long for two minutes -----------------------------------------------------------------------------

PAD = "Okay, so in this one small step here, "  # 8 words on every line: the script runs well past two minutes


def test_the_writer_sees_each_lines_word_range_beside_its_point(monkeypatch):
    monkeypatch.setenv("SYLLABYTE_PICTURES", "templates")
    plan = storyboard.skeleton(2)
    _, seen, _ = _run(monkeypatch, {"storyboard_plan": plan_board(plan), "storyboard_write": lines_board(plan),
                                    "storyboard_lines": storyboard._LineFixes(fixes=[])})
    write_prompt = seen[1][1]
    lo, hi = plan[0].beats[0].words
    assert f"point: You'll be able to trace a loop by hand and predict what it returns.\n    words: {lo}-{hi}" \
        in write_prompt


def test_a_script_too_long_for_two_minutes_is_written_once_more_naming_its_longest_lines(monkeypatch):
    monkeypatch.setenv("SYLLABYTE_PICTURES", "templates")
    plan = storyboard.skeleton(2)
    script, seen, _ = _run(monkeypatch, {
        "storyboard_plan": plan_board(plan),
        "storyboard_write": [lines_board(plan, prefix=PAD), lines_board(plan)],
        "storyboard_lines": storyboard._LineFixes(fixes=[]),
    })
    writes = [t for s, t, _ in seen if s == "storyboard_write_l2"]
    assert len(writes) == 2 and "that fit a two-minute video" in writes[1] and "(its range is" in writes[1]
    assert script.word_count <= storyboard_plan.LENGTH_CAP_WORDS and PAD not in script.segments[0].beats[0].narration


def test_the_long_first_lines_are_kept_when_the_shorter_ones_fail_another_check(monkeypatch):
    monkeypatch.setenv("SYLLABYTE_PICTURES", "templates")
    plan = storyboard.skeleton(2)
    broken = lines_board(plan)
    broken.deliver_1.b1_explainer_feedback.narration = "word " * 60  # far over one line's limit
    script, seen, _ = _run(monkeypatch, {
        "storyboard_plan": plan_board(plan),
        "storyboard_write": [lines_board(plan, prefix=PAD), broken],
        "storyboard_lines": storyboard._LineFixes(fixes=[]),
    })
    assert len([s for s, _, _ in seen if s == "storyboard_write_l2"]) == 2
    assert script.word_count > storyboard_plan.LENGTH_CAP_WORDS and "word word" not in script.segments[2].beats[0].narration


# ---- the length rule for every emphasis (plan/explanation-emphasis-plan.md D8) -------------------------------------
# The test lines run 182 words plain and 302 with PAD, so the target and the most are set around them.


def _bands(monkeypatch, target, most):
    monkeypatch.setattr(storyboard_plan, "LENGTH_TARGET_WORDS", target)
    monkeypatch.setattr(storyboard_plan, "LENGTH_MAX_WORDS", most)


def _writes(seen):
    return [t for s, t, _ in seen if s == "storyboard_write_l2"]


def test_a_rewrite_past_the_target_but_within_the_most_is_kept_and_recorded(monkeypatch):
    monkeypatch.setenv("SYLLABYTE_PICTURES", "templates")
    _bands(monkeypatch, 200, 320)
    plan = storyboard.skeleton(2)
    script, seen, _ = _run(monkeypatch, {
        "storyboard_plan": plan_board(plan),
        "storyboard_write": [lines_board(plan, prefix=PAD), lines_board(plan, prefix=PAD)],
        "storyboard_lines": storyboard._LineFixes(fixes=[]),
    })
    writes = _writes(seen)
    assert len(writes) == 2  # no trim: within the most
    assert "aim for 200; go past it, up to 320, only for content this KU needs" in writes[1]
    assert "never for repetition, banter or a longer recap" in writes[1]
    assert 200 < script.word_count <= 320
    assert script.sequence["length"] == "over_target" and script.sequence["words"] == script.word_count


def test_a_rewrite_past_the_most_is_trimmed_once(monkeypatch):
    monkeypatch.setenv("SYLLABYTE_PICTURES", "templates")
    _bands(monkeypatch, 200, 280)
    plan = storyboard.skeleton(2)
    script, seen, _ = _run(monkeypatch, {
        "storyboard_plan": plan_board(plan),
        "storyboard_write": [lines_board(plan, prefix=PAD), lines_board(plan, prefix=PAD), lines_board(plan)],
        "storyboard_lines": storyboard._LineFixes(fixes=[]),
    })
    writes = _writes(seen)
    assert len(writes) == 3 and "more than the 280 a video may have at most" in writes[2]
    assert script.word_count <= 200 and script.sequence["length"] == "target"


def test_a_trim_that_fails_another_check_keeps_the_long_rewrite_flagged(monkeypatch):
    monkeypatch.setenv("SYLLABYTE_PICTURES", "templates")
    _bands(monkeypatch, 200, 280)
    plan = storyboard.skeleton(2)
    broken = lines_board(plan)
    broken.deliver_1.b1_explainer_feedback.narration = "word " * 60
    script, seen, _ = _run(monkeypatch, {
        "storyboard_plan": plan_board(plan),
        "storyboard_write": [lines_board(plan, prefix=PAD), lines_board(plan, prefix=PAD), broken],
        "storyboard_lines": storyboard._LineFixes(fixes=[]),
    })
    assert len(_writes(seen)) == 3
    assert script.word_count > 280 and script.sequence["length"] == "over_max"
    assert "word word" not in script.segments[2].beats[0].narration


def test_lines_within_the_target_are_written_once_and_say_so(monkeypatch):
    monkeypatch.setenv("SYLLABYTE_PICTURES", "templates")
    plan = storyboard.skeleton(2)
    script, seen, _ = _run(monkeypatch, {
        "storyboard_plan": plan_board(plan),
        "storyboard_write": [lines_board(plan)],
        "storyboard_lines": storyboard._LineFixes(fixes=[]),
    })
    assert len(_writes(seen)) == 1
    assert script.sequence == {"name": script.sequence["name"], "reason": script.sequence["reason"], "emphasis": "balanced", "tone": "casual",
                               "words": script.word_count, "length": "target"}


def test_the_emphasis_reaches_the_planner_and_the_writer_and_names_the_sequence(monkeypatch):
    # formal adds no planned beat at Level 2 (its parts have fixed lines there), so the example board still fits;
    # what each emphasis changes in the parts is tests/test_sequence.py's
    monkeypatch.setenv("SYLLABYTE_PICTURES", "templates")
    monkeypatch.setenv("SYLLABYTE_BEATS", "planned")
    plan = storyboard.skeleton(2)
    script, seen, _ = _run(monkeypatch, {
        "storyboard_plan": plan_board(plan),
        "storyboard_write": [lines_board(plan)],
        "storyboard_lines": storyboard._LineFixes(fixes=[]),
    }, emphasis="formal")
    systems = {s: system for s, _, system in seen}
    assert "MORE FORMAL DETAIL" in systems["storyboard_plan_l2"] and "MORE FORMAL DETAIL" in systems["storyboard_write_l2"]
    assert script.sequence["emphasis"] == "formal" and script.sequence["name"].endswith("+formal")


# --------------------------------------------------------------------------
# The dialogue tone (plan/dialogue-tone-plan.md)
# --------------------------------------------------------------------------


def test_the_academic_tone_plans_the_same_pictures_and_writes_plain_lines(monkeypatch):
    from script_generation_agent.slang import find_slang

    monkeypatch.setenv("SYLLABYTE_PICTURES", "templates")
    monkeypatch.setenv("SYLLABYTE_BEATS", "planned")
    plan = storyboard.skeleton(2)
    answers = lambda: {"storyboard_plan": plan_board(plan), "storyboard_write": [lines_board(plan), lines_board(plan)],  # noqa: E731
                       "storyboard_lines": storyboard._LineFixes(fixes=[])}
    casual, seen_casual, _ = _run(monkeypatch, answers())
    academic, seen, _ = _run(monkeypatch, answers(), tone="academic")
    by = lambda s: {stage: (prompt, system) for stage, prompt, system in s}  # noqa: E731
    # the pictures are planned exactly alike: same prompt, same system
    assert by(seen)["storyboard_plan_l2"] == by(seen_casual)["storyboard_plan_l2"]
    prompt, system = by(seen)["storyboard_write_l2"]
    assert "Academic voice" in system and "Casual phrases" not in system and "requires 2-6 of them" not in system
    assert "casual phrase:" not in prompt and "casual phrase:" not in system  # nor in the example it is shown
    assert find_slang(system.split("No slang and no casual phrases")[0]) == []
    lines = [b.narration for seg in academic.segments for b in seg.beats]
    assert [p for line in lines for p in find_slang(line)] == []
    assert [p for seg in casual.segments for b in seg.beats for p in find_slang(b.narration)]  # the casual one keeps them
    assert academic.sequence["tone"] == "academic" and academic.sequence["name"] == casual.sequence["name"]


def test_the_tone_leaves_the_sequence_and_refuses_an_unknown_one():
    import pytest

    from script_generation_agent.sequence import choose, with_tone

    casual, academic = choose(2), choose(2, tone="academic")
    assert with_tone(casual, "casual") is casual
    assert academic.parts == casual.parts and academic.name == casual.name and academic.refute == casual.refute
    assert "ACADEMIC" in academic.language and "academic" in academic.critique
    assert choose(3, emphasis="formal", tone="academic").emphasis == "formal"
    with pytest.raises(ValueError, match="tone"):
        choose(2, tone="pirate")


def _script_for(plan):
    return storyboard_plan.plan_to_script(plan_board(plan), plan, KU)


def test_academic_lines_take_no_casual_phrase():
    from script_generation_agent.script_writer import validate_dialogue

    from script_generation_agent.slang import find_slang

    plan = storyboard.no_phrases(storyboard.with_phrases(storyboard.skeleton(2), "ku-x"))
    assert not any(b.slang or b.phrase for seg in plan for b in seg.beats)
    script = storyboard_plan._with_lines(_script_for(plan), lines_board(plan), plan)
    had = [p for seg in script.segments for b in seg.beats for p in find_slang(b.narration)]
    assert had, "the example lines carry casual phrases to take out"
    # the casual check wants them; the academic one names each
    assert any("academic tone" in p for p in validate_dialogue(script, None, "academic"))
    log = storyboard.fix_slang(script, plan, ("Peter", "Stewie"), tone="academic")
    assert log and all("academic" in line for line in log)
    left = [b for seg in script.segments for b in seg.beats if find_slang(b.narration)]
    assert len(left) < len(had)
    # what code could not take out is sent back to the writer
    assert len([p for p in validate_dialogue(script, None, "academic") if "academic tone" in p]) == len(left)
    # and the casual check is not applied: no minimum of casual phrases
    assert not [p for p in validate_dialogue(script, None, "academic") if "slang phrase" in p]


def test_the_academic_remover_takes_a_phrase_out_without_breaking_the_line():
    from script_generation_agent.slang import _pattern

    cases = {
        ("Just one, no cap: we jump straight to seven.", "no cap"): "Just one: we jump straight to seven.",
        ("Wait, for real? Why does it start at five and not zero?", "for real"): "Why does it start at five and not zero?",
        ("Lowkey confused: why is it seven?", "lowkey"): "Confused: why is it seven?",
        ("Eight comparisons. That tracks.", "that tracks"): "Eight comparisons.",
        ("Okay, it clicked.", "it clicked"): None,  # nothing would stand: the writer rewrites it
    }
    for (line, phrase), want in cases.items():
        assert storyboard._strip_plain(line, _pattern(phrase)) == want


def test_the_academic_critic_and_example_lose_the_casual_phrases():
    from script_generation_agent.prompts import shared_rubric, storyboard_critique_system_prompt, voice_section
    from script_generation_agent.sequence import choose
    from script_generation_agent.slang import find_slang

    critic = storyboard_critique_system_prompt(2, explainer="Peter", peer="Stewie", seq=choose(2, tone="academic"))
    assert "academic tone" in critic and "requires 2-6" not in critic
    assert "requires 2-6" in storyboard_critique_system_prompt(2, explainer="Peter", peer="Stewie", seq=choose(2))
    assert shared_rubric("casual") != shared_rubric("academic")
    assert '"no cap"' in voice_section("academic", "", peer="Stewie")  # the phrases to avoid are named
    example = storyboard_plan.write_example(2, None, explainer="Peter", peer="Stewie")
    plain = storyboard.plain_example(example, "academic")
    assert storyboard.plain_example(example, "casual") == example
    assert find_slang(example) and not find_slang(plain) and "casual phrase:" not in plain
