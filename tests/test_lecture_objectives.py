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
        assert "fewest units" in prompt and "objective" in prompt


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
