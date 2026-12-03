"""Tap a term (assessment_agent/glossary.py): which terms a video offers and when. The model call is faked."""

from __future__ import annotations

import json

from assessment_agent import glossary
from assessment_agent.glossary import Glossary, GlossaryEntry, place_terms, spoken_words, words_from_transcript, write_glossary
from test_storyboard import KU


def words(text: str, start: float = 0.0) -> list[tuple[str, float, float]]:
    """One word a second from `start`."""
    return [(w, start + k, start + k + 1) for k, w in enumerate(text.split())]


def entry(term: str, *said: str, definition: str = "What it means.", slide: int | None = None) -> GlossaryEntry:
    return GlossaryEntry(term=term, said_as=list(said), definition=definition, slide=slide)


def test_a_term_is_found_each_time_it_is_said_whatever_its_case_punctuation_or_plural():
    said = words("The Central Limit Theorem, again: central limit theorems.")
    (t,) = place_terms([entry("central limit theorem")], said)
    assert t["spans"] == [[1, 4], [5, 8]]


def test_every_wording_counts_and_a_hyphen_splits_a_word():
    said = words("By the CLT, the moment-generating function of Z_n tends to e")
    terms = place_terms([entry("central limit theorem", "CLT"), entry("moment generating function", "moment-generating function")], said)
    assert [(t["term"], t["spans"]) for t in terms] == [("central limit theorem", [[2, 3]]), ("moment generating function", [[4, 6]])]


def test_the_longer_wording_wins_a_word_two_terms_name():
    said = words("the standard normal distribution is a normal distribution")
    terms = place_terms([entry("normal distribution"), entry("standard normal distribution")], said)
    assert {t["term"]: t["spans"] for t in terms} == {"standard normal distribution": [[1, 4]], "normal distribution": [[6, 8]]}


def test_terms_never_said_badly_defined_or_named_twice_are_left_out():
    said = words("variance and the mean")
    log: list[str] = []
    terms = place_terms([
        entry("variance"), entry("Variance", definition="Again."), entry("skewness"),
        entry("mean", definition="word " * 41), entry("", "the"),
    ], said, log=log.append)
    assert [t["term"] for t in terms] == ["variance"]
    assert len(log) == 4 and any("never say" in m for m in log) and any("41 words" in m for m in log)


def test_a_slide_the_deck_lacks_is_dropped_and_dollar_signs_are_taken_out():
    (t,) = place_terms([entry("variance", definition="The spread, $\\sigma^2$.", slide=40)], words("variance"), slides={1, 2})
    assert t["slide"] is None and t["definition"] == "The spread, \\sigma^2."
    (t,) = place_terms([entry("variance", slide=2)], words("variance"), slides={1, 2})
    assert t["slide"] == 2


def test_terms_come_in_the_order_they_are_first_said():
    terms = place_terms([entry("variance"), entry("mean")], words("the mean then the variance"))
    assert [t["term"] for t in terms] == ["mean", "variance"]


def test_spoken_words_follow_each_beat_from_its_segments_start(tmp_path):
    (tmp_path / "audio").mkdir()
    items = [
        {"segment_index": 1, "srt_start": 10.0, "beat_durations": [3.0], "beat_words": [[{"word": "later", "start": 0.5, "end": 1.0}]]},
        {"segment_index": 0, "srt_start": 0.0, "beat_durations": [4.0, 6.0],
         "beat_words": [[{"word": "first", "start": 0.2, "end": 0.6}], [{"word": "second", "start": 1.0, "end": 1.4}]]},
    ]
    (tmp_path / "audio" / "segment_audio.json").write_text(json.dumps({"items": items}))
    assert spoken_words(tmp_path) == [("first", 0.2, 0.6), ("second", 5.0, 5.4), ("later", 10.5, 11.0)]


def test_without_word_timings_a_lines_words_are_spread_over_its_time():
    rows = [{"t": 0.0, "narration": "one two"}, {"t": 4.0, "narration": "three"}]
    assert words_from_transcript(rows, 6.0) == [("one", 0.0, 2.0), ("two", 2.0, 4.0), ("three", 4.0, 6.0)]


def test_the_model_sees_the_lines_and_the_slides(monkeypatch):
    seen = {}

    def fake(**kw):
        seen.update(kw)
        return Glossary(terms=[entry("variance")])

    monkeypatch.setattr(glossary, "structured", fake)
    script = {"segments": [{"beats": [{"narration": "The variance is the spread."}, {"narration": ""}]}]}
    assert [e.term for e in write_glossary(KU, script, "[slide 3]\nVariance: E[(X-mu)^2]")] == ["variance"]
    text = seen["content"][0]["text"]
    assert "The variance is the spread." in text and "[slide 3]" in text and KU.title in text
    assert seen["stage"] == "glossary" and "every technical term" in seen["system"]
