"""The video's quiz question is the peer's question (the "predict" line): the video pauses right after the peer asks
it, before the explainer's answer is said or drawn, and the multiple-choice question is written from it. No LLM calls,
no rendering."""

from __future__ import annotations

import pytest

from animation_agent.tts import QUESTION_GAP_SECONDS, _dialogue_voices_and_gaps
from animation_agent.ui_manifest import (
    QUESTION_PAUSE_AFTER_S,
    checkpoint_position,
    checkpoint_segment_index,
    checkpoint_times,
    question_beat,
)
from assessment_agent.video_app_data import video_prompt
from script_generation_agent.script_writer import validate_dialogue
from syllabyte_common.learner import SegmentSpan
from test_dialogue import make_script
from test_storyboard import KU

ASK = "So what does the bottom row give?"
ANSWER = "One times two plus one times one is three."


def _script(predict_at: int | None = 1) -> dict:
    beats = [{"narration": "Step one: the top row gives four.", "speaker": "explainer", "step": "build"},
             {"narration": ASK, "speaker": "peer", "step": "predict"},
             {"narration": ANSWER, "speaker": "explainer", "step": "build"}]
    if predict_at is None:
        beats[1]["step"] = "question"
    phases = ["prepare", "initiate", "deliver", "deliver", "end"]
    return {"ku_id": "ku-x", "segments": [
        {"phase": p, "source_refs": [], "beats": beats if i == 2 else [{"narration": "A line.", "speaker": "explainer",
                                                                         "step": "build"}]}
        for i, p in enumerate(phases)]}


SPANS = [SegmentSpan(phase=p, start=s, end=e) for p, s, e in
         [("prepare", 0, 10), ("initiate", 10, 20), ("deliver", 20, 32), ("deliver", 32, 50), ("end", 50, 60)]]


def _audio(words: bool = True) -> list[dict]:
    audio = [{"segment_index": i, "beat_durations": [s.end - s.start]} for i, s in enumerate(SPANS)]
    # the deliver segment: 3.0 s, then the question (spoken for 2.0 s, then its 1.0 s gap), then the answer
    audio[2]["beat_durations"] = [3.0, 2.0 + QUESTION_GAP_SECONDS, 12 - 3.0 - 2.0 - QUESTION_GAP_SECONDS]
    if words:
        audio[2]["beat_words"] = [[], [{"word": "So", "start": 0.0, "end": 0.3}, {"word": "give?", "start": 1.6,
                                                                                 "end": 2.0}], []]
    return audio


def test_the_video_pauses_just_after_the_peers_question_before_the_answer():
    t = checkpoint_times(_script(), SPANS, _audio())
    assert t == {"t": pytest.approx(20 + 3.0 + 2.0 + QUESTION_PAUSE_AFTER_S), "rewatch_from": 20, "segment_idx": 2,
                 "beat_idx": 1}
    answer_starts = 20 + 3.0 + 2.0 + QUESTION_GAP_SECONDS
    # the app checks the time every 0.25 s, up to 0.5 s of video at double speed: still in the silence
    assert t["t"] + 0.5 < answer_starts


def test_without_word_timings_the_pause_is_at_the_end_of_the_spoken_question():
    t = checkpoint_times(_script(), SPANS, _audio(words=False))
    assert t["t"] == pytest.approx(20 + 3.0 + 2.0 + QUESTION_PAUSE_AFTER_S)


def test_a_script_without_the_peers_question_keeps_the_earlier_rule():
    script = _script(predict_at=None)
    assert question_beat(script) is None
    assert checkpoint_times(script, SPANS, _audio()) == {"t": 50, "rewatch_from": 32, "segment_idx": 3,
                                                         "beat_idx": None}
    assert checkpoint_segment_index(script) == 3 and checkpoint_position(script) == {"segment_idx": 3, "beat_idx": None}
    assert checkpoint_position(_script()) == {"segment_idx": 2, "beat_idx": 1}


def test_the_question_is_followed_by_a_silence_the_answer_does_not_start_in():
    script = make_script()
    for i, seg in enumerate(script.segments):
        _, gaps = _dialogue_voices_and_gaps(script, i)
        for j, beat in enumerate(seg.beats):
            assert (gaps[j] == QUESTION_GAP_SECONDS) == (beat.step == "predict")


def test_the_quiz_question_is_written_from_the_peers_question_and_answered_by_the_next_line():
    prompt = video_prompt(KU, _script(), "slides", [2, 3], 2, level=2, beat_idx=1)
    assert ASK in prompt and ANSWER in prompt
    assert "THAT question as the multiple-choice question" in prompt
    assert "Each wrong option gives a DIFFERENT answer" in prompt  # not the right answer with a wrong reason
    assert "Apply/Analyze" not in prompt  # the level's generic check is the earlier rule's
    earlier = video_prompt(KU, _script(predict_at=None), "slides", [2, 3], 3, level=2)
    assert "the last deliver segment" in earlier and ASK not in earlier.split("Narration by segment")[0]


def _critic_run(monkeypatch, flagged_rounds: dict[str, list[str]], must_pass=()):
    """generate_with_critic with a fake critic: round suffix -> the ids it objects to. Returns (makes, flags)."""
    import assessment_agent.item_writing as iw

    def fake_critic(_text, _material, _images, ids, *, stage, **_):
        suffix = stage.rsplit("_", 1)[1]
        return [iw.Verdict(id=i, ok=i not in flagged_rounds.get(suffix, []), issue="bad") for i in ids]

    monkeypatch.setattr(iw, "critic_pass", fake_critic)
    makes = []
    _, flags = iw.generate_with_critic(make=lambda extra: makes.append(extra) or "g", describe=str,
                                       ids_of=lambda g: ["cp-x", "ns-x"], material=("", []), stage="video_x",
                                       model="m", manifest=None, log=lambda m: None, must_pass=must_pass)
    return makes, flags


def test_a_quiz_question_still_flagged_after_the_rewrite_gets_one_more(monkeypatch):
    still = {"critic": ["cp-x"], "critic2": ["cp-x"]}
    makes, flags = _critic_run(monkeypatch, still, must_pass=("cp-x",))
    assert len(makes) == 3 and flags == []
    makes, flags = _critic_run(monkeypatch, still)  # other callers keep one rewrite
    assert len(makes) == 2 and [f["id"] for f in flags] == ["cp-x"]
    makes, _ = _critic_run(monkeypatch, {"critic": ["ns-x"], "critic2": ["ns-x"]}, must_pass=("cp-x",))
    assert len(makes) == 2  # only the named ids get the extra round


def test_the_checker_wants_the_predict_line_to_be_the_peers_question_answered_by_the_explainer():
    script = make_script()
    seg, j = next((seg, j) for seg in script.segments for j, b in enumerate(seg.beats) if b.step == "predict")
    assert validate_dialogue(script) == []
    seg.beats[j].narration = seg.beats[j].narration.rstrip("?") + "."
    assert any("end it with a question mark" in p for p in validate_dialogue(script))
    seg.beats[j].narration += "?"
    seg.beats[j].speaker = "explainer"
    assert any("the predict line is the peer's question" in p for p in validate_dialogue(script))
    seg.beats[j].speaker, seg.beats[j + 1].speaker = "peer", "peer"
    assert any("the explainer answers the peer's predict question" in p for p in validate_dialogue(script))
