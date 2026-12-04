"""Units as learning objectives (plan/lecture-objectives-plan.md): fields, extraction prompt, id cleaning."""

from __future__ import annotations

from curriculum_alignment_agent.deck_kus import UPLOAD_SYSTEM, UploadKU, UploadKUList, clean_deck_kus
from curriculum_alignment_agent.ku_extractor import SYSTEM_PROMPT
from schema_limits import optional_and_union_fields
from syllabyte_common.models import Exclusion, KnowledgeUnit, Slide, SlideDeck, SlideRef

OLD_KU = {  # a KU as stored before the lecture plan step: none of the new fields
    "id": "ku-clt-statement", "title": "The Central Limit Theorem", "summary": "Standardized sums tend to N(0,1).",
    "bloom_level": "understand", "cognitive_load": "medium", "prerequisites": [],
    "source_refs": [{"deck_name": "ch9", "slide_number": 8}], "visual_idea": "x", "short_worthiness": 4,
    "short_worthiness_reason": "x", "kind": "concept",
}


def test_a_ku_stored_before_the_plan_step_still_loads_with_empty_objective_fields():
    ku = KnowledgeUnit.model_validate(OLD_KU)
    assert ku.objective == "" and ku.unit_type is None
    assert ku.covers == [] and ku.supporting == [] and ku.excludes == []


def test_the_extraction_prompt_has_no_60_90_second_rule_and_no_split_rule():
    for prompt in (SYSTEM_PROMPT, UPLOAD_SYSTEM):
        assert "60-90" not in prompt and "150-220" not in prompt
        assert "split it into multiple narrower" not in prompt
        assert "as many well-scoped" not in prompt
        assert "fits one ~2 minute" in prompt and "separate algorithms" in prompt


def test_the_extraction_schema_stays_inside_the_structured_output_limits():
    optional, union = optional_and_union_fields(UploadKUList.model_json_schema())
    assert optional <= 24 and union <= 16


DECK = SlideDeck(name="d9", source_path="d9.pdf", slides=[Slide(deck_name="d9", slide_number=n, text=f"page {n}") for n in (1, 2)])


def uku(id_: str, *, supporting=(), excludes=()) -> UploadKU:
    return UploadKU(
        id=id_, title=id_, short_title=id_, summary=id_, bloom_level="understand", cognitive_load="low",
        source_refs=[SlideRef(deck_name="d9", slide_number=1)], visual_idea="x", short_worthiness=3,
        short_worthiness_reason="x", supporting=list(supporting), excludes=[Exclusion(what=w, unit=u) for w, u in excludes],
    )


def test_supporting_and_excluded_units_follow_renamed_ids_and_drop_unknown_ones():
    kus = [
        uku("ku-a"),
        uku("ku-b", supporting=["ku-a", "ku-old", "ku-nowhere", "ku-b"],
            excludes=[("the proof", "ku-a"), ("a lemma", "ku-nowhere"), ("itself", "ku-b")]),
    ]
    out = clean_deck_kus(kus, DECK, earlier_ids={"ku-a", "ku-old"}, taken_ids={"ku-a", "ku-old"})
    assert [k.id for k in out] == ["ku-a-2", "ku-b"]
    assert out[1].supporting == ["ku-a-2", "ku-old"]
    assert [(e.what, e.unit) for e in out[1].excludes] == [("the proof", "ku-a-2")]


def test_objective_fields_survive_cleaning():
    k = uku("ku-a").model_copy(update={"objective": "After this video you can state the CLT.", "unit_type": "concept",
                                       "covers": ["standardized sum"]})
    out = clean_deck_kus([k], DECK, earlier_ids=set(), taken_ids=set())
    assert out[0].objective.startswith("After this video") and out[0].unit_type == "concept"
    assert out[0].covers == ["standardized sum"]


# --------------------------------------------------------------------------
# the lecture plan step (lecture_plan.py), model calls faked
# --------------------------------------------------------------------------

from curriculum_alignment_agent import lecture_plan  # noqa: E402
from curriculum_alignment_agent.deck_kus import EarlierKu  # noqa: E402
from curriculum_alignment_agent.lecture_plan import (  # noqa: E402
    DroppedCandidate, Essential, LeftOutSlide, LecturePlan, Outcome, PlannedUnit, apply_plan, plan_lecture, plan_problems,
)

DECK4 = SlideDeck(name="ch9", source_path="ch9.txt", slides=[Slide(deck_name="ch9", slide_number=n, text=f"page {n}") for n in (1, 2, 3, 4)])
SYLLABUS = "Learning outcomes: Students will be able to apply the central limit theorem to sample means."


def cand(id_: str, slides, prereqs=(), **extra) -> UploadKU:
    return UploadKU(**{
        "id": id_, "title": id_, "short_title": id_, "summary": f"about {id_}", "bloom_level": "understand",
        "cognitive_load": "low", "prerequisites": list(prereqs),
        "source_refs": [SlideRef(deck_name="ch9", slide_number=n) for n in slides],
        "visual_idea": f"picture of {id_}", "short_worthiness": 3, "short_worthiness_reason": "x", **extra,
    })


CANDS = [
    cand("ku-lln", [2]),
    cand("ku-lln-to-clt", [3], ["ku-lln"]),
    cand("ku-clt-statement", [3], ["ku-lln-to-clt"], bloom_level="apply", correction="The slide drops 'finite variance'."),
    cand("ku-clt-mgf-proof", [4], ["ku-clt-statement"]),
]


def unit(id_: str, from_ids, slides, unit_type="concept", objective=None, supporting=(), excludes=()) -> PlannedUnit:
    return PlannedUnit(
        id=id_, from_ids=list(from_ids), title=f"T {id_}", short_title=id_, summary=f"S {id_}",
        objective=objective or f"After this video you can state {id_}.", unit_type=unit_type, covers=["x"],
        supporting=list(supporting), excludes=[Exclusion(what=w, unit=u) for w, u in excludes], slides=list(slides),
        visual_idea="",
    )


def good_plan(**changes) -> LecturePlan:
    plan = LecturePlan(
        essentials=[Essential(what="CLT", unit_type="concept", slides=[3], unit="ku-clt")],
        units=[
            unit("ku-lln", ["ku-lln"], [2]),
            unit("ku-clt", ["ku-clt-statement", "ku-lln-to-clt"], [3], excludes=[("the MGF proof", "ku-clt-mgf-proof")]),
            unit("ku-clt-mgf-proof", ["ku-clt-mgf-proof"], [4], unit_type="reasoning", supporting=["ku-clt-statement"]),
        ],
        left_out=[LeftOutSlide(slide=1, reason="title")],
        dropped=[],
        outcomes=[Outcome(text="apply the central limit theorem to sample means", units=["ku-clt"], uncovered="")],
    )
    return plan.model_copy(update=changes)


def test_a_good_plan_has_no_problems():
    problems, flags = plan_problems(good_plan(), CANDS, DECK4, set(), SYLLABUS)
    assert problems == [] and flags == []


def test_a_merge_points_prerequisites_and_supporting_links_at_the_unit_that_took_the_candidate():
    out = {k.id: k for k in apply_plan(good_plan(), CANDS, DECK4, set())}
    assert list(out) == ["ku-lln", "ku-clt", "ku-clt-mgf-proof"]
    # ku-clt-statement needed ku-lln-to-clt, merged into the same unit: no self link; ku-lln-to-clt needed ku-lln
    assert out["ku-clt"].prerequisites == ["ku-lln"]
    # the proof needed ku-clt-statement, now ku-clt; its supporting link follows too
    assert out["ku-clt-mgf-proof"].prerequisites == ["ku-clt"]
    assert out["ku-clt-mgf-proof"].supporting == ["ku-clt"]
    assert [(e.what, e.unit) for e in out["ku-clt"].excludes] == [("the MGF proof", "ku-clt-mgf-proof")]


def test_a_merged_unit_keeps_its_candidates_corrections_and_highest_level():
    out = {k.id: k for k in apply_plan(good_plan(), CANDS, DECK4, set())}
    clt = out["ku-clt"]
    assert clt.correction == "The slide drops 'finite variance'."
    assert clt.bloom_level == "apply"
    assert clt.visual_idea == "picture of ku-clt-statement"  # from the main candidate
    assert clt.objective.startswith("After this video") and clt.unit_type == "concept"
    assert [(r.deck_name, r.slide_number) for r in clt.source_refs] == [("ch9", 3)]


def test_a_slide_in_no_unit_and_not_left_out_is_a_problem():
    problems, _ = plan_problems(good_plan(left_out=[]), CANDS, DECK4, set(), SYLLABUS)
    assert any("slides neither in a unit nor left out: 1" in p for p in problems)


def test_a_candidate_in_no_unit_and_not_dropped_is_a_problem():
    plan = good_plan()
    plan.units[2] = unit("ku-other", ["ku-lln"], [4], unit_type="reasoning")
    problems, _ = plan_problems(plan, CANDS, DECK4, set(), SYLLABUS)
    assert any("not dropped: ku-clt-mgf-proof" in p for p in problems)


def test_two_units_on_the_same_slides_are_a_problem_unless_one_is_the_others_proof():
    plan = good_plan()
    plan.units[2] = unit("ku-clt-mgf-proof", ["ku-clt-mgf-proof"], [3], unit_type="reasoning")
    plan.left_out.append(LeftOutSlide(slide=4, reason="x"))
    assert not any("same slides" in p for p in plan_problems(plan, CANDS, DECK4, set(), SYLLABUS)[0])
    plan.units[2] = unit("ku-clt-mgf-proof", ["ku-clt-mgf-proof"], [3], unit_type="concept")
    assert any("same slides" in p for p in plan_problems(plan, CANDS, DECK4, set(), SYLLABUS)[0])


def test_links_to_nothing_or_to_itself_are_problems():
    plan = good_plan()
    plan.units[0] = unit("ku-lln", ["ku-lln"], [2], supporting=["ku-lln", "ku-nowhere", "ku-old"])
    problems, _ = plan_problems(plan, CANDS, DECK4, {"ku-old"}, SYLLABUS)
    assert any("supporting names ku-lln, ku-nowhere" in p for p in problems)


def test_an_objective_that_reads_as_two_is_flagged_not_retried():
    plan = good_plan()
    plan.units[0] = unit("ku-lln", ["ku-lln"], [2], objective="After this video you can state the LLN and prove it.")
    problems, flags = plan_problems(plan, CANDS, DECK4, set(), SYLLABUS)
    assert problems == [] and any("two objectives" in f for f in flags)


def test_an_outcome_must_be_quoted_from_the_syllabus_and_an_uncovered_one_is_a_flag():
    plan = good_plan(outcomes=[
        Outcome(text="understand everything about limits", units=["ku-clt"], uncovered=""),
        Outcome(text="Apply the Central Limit Theorem to sample means.", units=[], uncovered="only stated, no examples"),
    ])
    problems, flags = plan_problems(plan, CANDS, DECK4, set(), SYLLABUS)
    assert any("not found word for word" in p and "everything" in p for p in problems)
    assert any("not taught by any unit" in f and "only stated" in f for f in flags)


def test_a_unit_covering_more_than_one_video_teaches_is_sent_back():
    plan = good_plan()
    plan.units[1] = plan.units[1].model_copy(update={"covers": [f"idea {i}" for i in range(7)]})
    problems, _ = plan_problems(plan, CANDS, DECK4, set(), SYLLABUS)
    assert any("unit ku-clt covers 7 things" in p for p in problems)
    plan.units[1] = plan.units[1].model_copy(update={"covers": [f"idea {i}" for i in range(6)]})
    assert plan_problems(plan, CANDS, DECK4, set(), SYLLABUS)[0] == []


def test_a_review_only_lecture_gives_no_units():
    plan = LecturePlan(
        essentials=[], units=[], outcomes=[],
        left_out=[LeftOutSlide(slide=n, reason="repeats lecture 8") for n in (1, 2, 3, 4)],
        dropped=[DroppedCandidate(candidate=k.id, reason="repeats ku-old") for k in CANDS],
    )
    assert plan_problems(plan, CANDS, DECK4, {"ku-old"}, SYLLABUS) == ([], [])
    assert apply_plan(plan, CANDS, DECK4, {"ku-old"}) == []


def fake_calls(monkeypatch, *answers):
    calls: list[str] = []

    def fake(**kw):
        calls.append(kw["content"][-1]["text"])
        return answers[len(calls) - 1]

    monkeypatch.setattr(lecture_plan, "structured", fake)
    return calls


def run_plan(cands=CANDS):
    return plan_lecture(cands, DECK4, course_name="Prob", syllabus_text=SYLLABUS, lecture_n=9, lecture_title="Limits",
                        earlier=[EarlierKu(id="ku-old", title="Old", summary="", lecture_n=8)])


def test_a_plan_with_problems_is_asked_for_once_more_with_them(monkeypatch):
    calls = fake_calls(monkeypatch, good_plan(left_out=[]), good_plan())
    units, record = run_plan()
    assert len(calls) == 2 and "slides neither in a unit nor left out: 1" in calls[1]
    assert [u.id for u in units] == ["ku-lln", "ku-clt", "ku-clt-mgf-proof"]
    assert record["applied"] and record["flags"] == []
    assert record["merges"] == [{"unit": "ku-clt", "from": ["ku-clt-statement", "ku-lln-to-clt"]}]


def test_problems_left_after_the_second_answer_are_kept_as_flags(monkeypatch):
    fake_calls(monkeypatch, good_plan(left_out=[]), good_plan(left_out=[]))
    units, record = run_plan()
    assert record["applied"] and len(units) == 3
    assert any("slides neither in a unit nor left out" in f for f in record["flags"])


def test_a_plan_naming_unknown_candidates_is_not_applied(monkeypatch):
    bad = good_plan()
    bad.units[0] = unit("ku-lln", ["ku-invented"], [2])
    fake_calls(monkeypatch, bad, bad)
    units, record = run_plan()
    assert units == CANDS and not record["applied"]
    assert "ku-invented" in record["flags"][0]


def test_an_essential_no_candidate_taught_gets_a_new_unit_with_medium_fields():
    plan = good_plan()
    new = unit("ku-correlation", [], [2, 4], unit_type="reasoning").model_copy(update={"visual_idea": "a scatter on a line"})
    plan.units.append(new)
    assert plan_problems(plan, CANDS, DECK4, set(), SYLLABUS)[0] == []
    out = {k.id: k for k in apply_plan(plan, CANDS, DECK4, set())}
    k = out["ku-correlation"]
    assert k.visual_idea == "a scatter on a line" and k.kind == "concept" and k.cognitive_load == "medium"
    assert k.correction == "" and k.prerequisites == []


def test_only_the_new_units_are_checked_for_slips(monkeypatch):
    from curriculum_alignment_agent import deck_kus

    plan = good_plan()
    plan.units.append(unit("ku-correlation", [], [4], unit_type="reasoning"))
    fake_calls(monkeypatch, plan)
    monkeypatch.setattr(deck_kus, "structured", lambda **kw: UploadKUList(knowledge_units=CANDS))
    checked: list[list[str]] = []

    def check(kus, deck, **kw):
        checked.append([k.id for k in kus])
        return [k.model_copy(update={"summary": "checked"}) for k in kus]

    monkeypatch.setattr(deck_kus, "check_kus", check)
    record: dict = {}
    out = deck_kus.extract_deck_kus(
        course_name="Prob", syllabus_text=SYLLABUS, lecture_n=9, lecture_title="Limits", deck=DECK4, earlier=[],
        taken_ids=set(), plan_record=record)
    assert checked == [[k.id for k in CANDS], ["ku-correlation"]]
    assert record["new_units"] == ["ku-correlation"]
    by_id = {k.id: k for k in out}
    assert by_id["ku-correlation"].summary == "checked" and by_id["ku-clt"].summary == "S ku-clt"


def test_a_failed_plan_call_keeps_the_extracted_units():
    units, record = run_plan()  # conftest makes the call fail
    assert units == CANDS and not record["applied"]


def test_the_plan_schema_stays_inside_the_structured_output_limits():
    optional, union = optional_and_union_fields(LecturePlan.model_json_schema())
    assert optional <= 24 and union <= 16


# --------------------------------------------------------------------------
# video, picture, critic and question briefs (L5)
# --------------------------------------------------------------------------

import hashlib  # noqa: E402
import json  # noqa: E402

from assessment_agent.bank_writing import bank_prompt  # noqa: E402
from assessment_agent.question_writing import question_prompt  # noqa: E402
from assessment_agent.video_app_data import video_prompt  # noqa: E402
from script_generation_agent import picture_plan  # noqa: E402
from script_generation_agent.prompts import build_critique_prompt, build_script_prompt  # noqa: E402
from syllabyte_common.models import scope_lines  # noqa: E402

OLD = KnowledgeUnit.model_validate(OLD_KU)
NEW = OLD.model_copy(update={
    "objective": "After this video you can state the CLT for a sum of i.i.d. variables.",
    "unit_type": "concept",
    "covers": ["standardized sum", "the 1/sqrt(n) scale"],
    "supporting": ["ku-weak-lln"],
    "excludes": [Exclusion(what="the MGF proof", unit="ku-clt-mgf-proof")],
})
SCRIPT = {"segments": [{"phase": "deliver", "narration": "Sums settle down."}]}


def test_a_unit_without_objective_fields_gets_todays_script_prompt_exactly():
    assert build_script_prompt(OLD, "SLIDES") == f"""\
Knowledge Unit to script:
  id: {OLD.id}
  title: {OLD.title}
  summary: {OLD.summary}
  bloom_level: {OLD.bloom_level}
  cognitive_load: {OLD.cognitive_load}
  visual_idea (suggestion, not mandatory): {OLD.visual_idea}

Source material (the ONLY facts you may draw on):
SLIDES

Write the 5-segment CLT-bLM script for this Knowledge Unit now.
"""


def test_the_script_prompt_carries_the_objective_and_what_to_leave_out():
    p = build_script_prompt(NEW, "SLIDES")
    assert "  objective (this video's one goal" in p and NEW.objective in p
    assert "ONE worked example is enough, the rest at most named): standardized sum; the 1/sqrt(n) scale" in p
    assert "never ask the viewer about it): weak lln" in p
    assert "leave them out" in p and "the MGF proof" in p
    assert "visual_idea (suggestion, not mandatory): x\n  objective" in p and "\n\nSource material" in p


def test_question_briefs_carry_the_objective_only_when_the_unit_has_one():
    for build in (lambda k: bank_prompt(k, [], "S"), lambda k: question_prompt(k, [], "basic", "S", [])):
        old, new = build(OLD), build(NEW)
        assert "It builds on: none\n\nWrite" in old and "Objective of this unit" not in old
        assert f"It builds on: none\nObjective of this unit's video: {NEW.objective}" in new
        assert "no question here may need them: the MGF proof" in new
        assert "not a neighbouring unit's.\n\nWrite" in new


def test_the_video_questions_brief_carries_the_objective():
    old = video_prompt(OLD, SCRIPT, "S", [0], 0)
    new = video_prompt(NEW, SCRIPT, "S", [0], 0)
    assert f"Summary: {OLD.summary}\n\nNarration" in old
    assert f"Objective of this unit's video: {NEW.objective}" in new


def test_the_critic_checks_scope_only_for_a_planned_unit():
    assert build_critique_prompt("{}", "S", scope=scope_lines(OLD, "critic")) == build_critique_prompt("{}", "S")
    p = build_critique_prompt("{}", "S", scope=scope_lines(NEW, "critic"))
    assert 'issue starting "scope:"' in p and "It must leave out (other videos teach them): the MGF proof" in p
    assert p.index("Scope.") < p.index("Script to critique")


def test_the_picture_plan_sees_the_objective_and_old_units_keep_their_cache_keys():
    raw = json.dumps([OLD.title, OLD.summary, OLD.visual_idea, picture_plan.FAMILIES_VERSION])
    assert picture_plan._key(OLD) == f"{OLD.id}:{hashlib.sha256(raw.encode()).hexdigest()[:12]}"
    assert picture_plan._key(NEW) != picture_plan._key(OLD)
    assert picture_plan._scope(OLD) == ""
    assert "leave out (other videos show these): the MGF proof" in picture_plan._scope(NEW)


def test_a_degenerate_extraction_is_asked_for_once_more(monkeypatch):
    from curriculum_alignment_agent import deck_kus

    big = SlideDeck(name="ch9", source_path="ch9.txt", slides=[Slide(deck_name="ch9", slide_number=n, text="p") for n in range(1, 41)])
    bad = UploadKUList(knowledge_units=[CANDS[0].model_copy(update={"source_refs": []})])
    good = UploadKUList(knowledge_units=[cand(f"ku-{i}", [i]) for i in (1, 10, 20)])
    answers = iter([bad, good])
    monkeypatch.setattr(deck_kus, "structured", lambda **kw: next(answers))
    monkeypatch.setattr(deck_kus, "check_kus", lambda kus, deck, **kw: kus)
    out = deck_kus.extract_deck_kus(course_name="C", syllabus_text="S", lecture_n=1, lecture_title="L", deck=big,
                                    earlier=[], taken_ids=set())
    assert [k.id for k in out] == ["ku-1", "ku-10", "ku-20"]
    assert deck_kus.degenerate(good.knowledge_units, big) == ""
    assert deck_kus.degenerate(good.knowledge_units[:2], big) == "2 units for 40 slides"


def test_the_video_brief_says_what_reaching_the_objective_takes_for_each_unit_type():
    proof = build_script_prompt(NEW.model_copy(update={"unit_type": "reasoning"}), "S")
    assert "every step of the argument the slides give" in proof and "conclusion, said in words" in proof
    applied = build_script_prompt(NEW.model_copy(update={"unit_type": "application"}), "S")
    assert "final answer: the number is computed and said aloud" in applied and "every step of the argument" not in applied
    assert "state the method or formula in general once" in applied
    concept = build_script_prompt(NEW, "S")
    assert "precisely once, in general and with its conditions" in concept
    for p in (proof, applied, concept):
        assert "answers the viewer's pause gives the result itself" in p
        assert "never re-derive or re-explain it" in p
    assert "reaching the objective" not in build_script_prompt(OLD, "S")


# --------------------------------------------------------------------------
# SYLLABYTE_LECTURE_PLAN=off: the extraction as it was before the lecture plan
# --------------------------------------------------------------------------


def run_extraction(monkeypatch, env: str | None):
    from curriculum_alignment_agent import deck_kus

    if env is None:
        monkeypatch.delenv("SYLLABYTE_LECTURE_PLAN", raising=False)
    else:
        monkeypatch.setenv("SYLLABYTE_LECTURE_PLAN", env)
    systems: list[str] = []

    def extract(**kw):
        systems.append(kw["system"])
        return UploadKUList(knowledge_units=[cand("ku-a", [1]), cand("ku-b", [2], ["ku-a"])])

    monkeypatch.setattr(deck_kus, "structured", extract)
    monkeypatch.setattr(deck_kus, "check_kus", lambda kus, deck, **kw: kus)
    planned: list[int] = []
    monkeypatch.setattr(lecture_plan, "plan_lecture", lambda c, *a, **kw: planned.append(1) or (c, {"applied": True, "flags": []}))
    record: dict = {}
    out = deck_kus.extract_deck_kus(course_name="C", syllabus_text="S", lecture_n=1, lecture_title="L", deck=DECK4,
                                    earlier=[], taken_ids=set(), plan_record=record)
    return systems, planned, out, record


def test_by_default_uploads_use_the_new_prompt_and_the_plan_step(monkeypatch):
    systems, planned, _, record = run_extraction(monkeypatch, None)
    assert systems == [UPLOAD_SYSTEM] and planned == [1] and record["applied"] is True


def test_switched_off_uploads_use_the_old_prompt_and_skip_the_plan_step(monkeypatch):
    from curriculum_alignment_agent.deck_kus import LEGACY_UPLOAD_SYSTEM

    for off in ("off", "OFF", "0", "false", "no"):
        systems, planned, out, record = run_extraction(monkeypatch, off)
        assert systems == [LEGACY_UPLOAD_SYSTEM] and planned == []
        assert record == {"applied": False, "off": True, "flags": []}
        assert [k.id for k in out] == ["ku-a", "ku-b"] and all(k.objective == "" for k in out)
    assert "60-90 second" in LEGACY_UPLOAD_SYSTEM and "split it into multiple narrower KUs" in LEGACY_UPLOAD_SYSTEM
    assert "short_title" in LEGACY_UPLOAD_SYSTEM and "correction" in LEGACY_UPLOAD_SYSTEM  # the upload additions stay
    assert "objective" not in LEGACY_UPLOAD_SYSTEM


def test_the_command_line_extraction_follows_the_switch(monkeypatch):
    from curriculum_alignment_agent import ku_extractor

    monkeypatch.setenv("SYLLABYTE_LECTURE_PLAN", "off")
    assert ku_extractor.system_prompt() == ku_extractor.LEGACY_SYSTEM_PROMPT
    monkeypatch.delenv("SYLLABYTE_LECTURE_PLAN")
    assert ku_extractor.system_prompt() == ku_extractor.SYSTEM_PROMPT


def test_switched_off_a_unit_gets_todays_briefs_because_it_has_no_objective_fields():
    assert scope_lines(uku("ku-a"), "video") == "" and build_script_prompt(uku("ku-a"), "S").count("objective") == 0
