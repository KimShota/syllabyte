"""Shared test setup: no test may reach the Anthropic API."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _no_picture_plan_calls(monkeypatch, tmp_path):
    """The picture plan classifies a KU with an LLM call and caches it under runs/. Tests that need a plan pass
    one (write_storyboard(picture=...)); anything else fails here instead of calling the API."""
    from script_generation_agent import picture_plan

    def refuse(**kw):
        raise AssertionError("a test tried to classify a KU's picture with the API; pass picture= instead")

    monkeypatch.setattr(picture_plan, "structured", refuse)
    monkeypatch.setattr(picture_plan, "CACHE", tmp_path / "picture-plans.json")


@pytest.fixture(autouse=True)
def _one_call_storyboards_in_tests(monkeypatch):
    """The storyboard tests fake the one-call stages (storyboard_l2, storyboard_fix, storyboard_lines), so they
    run with one call; tests of plan, then write (the default) set SYLLABYTE_STORYBOARD themselves."""
    monkeypatch.setenv("SYLLABYTE_STORYBOARD", "one_call")


@pytest.fixture(autouse=True)
def _no_glossary_calls(monkeypatch):
    """The video job writes a glossary with an LLM call; tests that want terms fake write_glossary or its call."""
    from assessment_agent import glossary

    def refuse(**kw):
        raise AssertionError("a test tried to write a glossary with the API; fake glossary.structured instead")

    monkeypatch.setattr(glossary, "structured", refuse)


@pytest.fixture(autouse=True)
def _no_lecture_plan_calls(monkeypatch):
    """Extraction plans each lecture with an LLM call; here it fails, so the extracted units are kept (as when the
    call fails live). Tests of the plan fake lecture_plan.structured themselves."""
    from curriculum_alignment_agent import lecture_plan

    def refuse(**kw):
        raise AssertionError("a test tried to plan a lecture with the API; fake lecture_plan.structured instead")

    monkeypatch.setattr(lecture_plan, "structured", refuse)
