"""ElevenLabs voices (animation_agent/tts.py ElevenLabsBackend): word timings from its character alignment, the audio
it returns, the cast's ElevenLabs voices, and videos not waiting for each other's voices. No network: the HTTP call
is replaced."""

from __future__ import annotations

import base64
import threading

import numpy as np
import pytest
import soundfile as sf

from animation_agent import tts
from syllabyte_common.cast import Cast, CastError


def alignment(text: str, seconds_per_char: float = 0.05) -> dict:
    chars = list(text)
    return {
        "characters": chars,
        "character_start_times_seconds": [i * seconds_per_char for i in range(len(chars))],
        "character_end_times_seconds": [(i + 1) * seconds_per_char for i in range(len(chars))],
    }


def test_words_run_from_their_first_character_to_their_last_with_punctuation_kept():
    words = tts.elevenlabs_words(alignment("Wait, so  it's 3?"), "Wait, so  it's 3?", 1.0)
    assert [w.word for w in words] == ["Wait,", "so", "it's", "3?"]
    assert words[0].start == pytest.approx(0.0) and words[0].end == pytest.approx(0.25)  # "Wait," is characters 0-4
    assert words[1].start == pytest.approx(0.30)  # after the space
    assert all(a.end <= b.start for a, b in zip(words, words[1:]))


def test_without_an_alignment_the_words_are_estimated():
    words = tts.elevenlabs_words(None, "one two three", 3.0)
    assert [w.word for w in words] == ["one", "two", "three"]
    assert words[-1].end == pytest.approx(3.0)


def test_a_line_is_written_as_audio_with_its_words(monkeypatch, tmp_path):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key")
    pcm = (np.sin(np.linspace(0, 100, 24000)) * 10000).astype("<i2").tobytes()  # one second
    sent = {}

    def fake_request(self, text, voice_id):
        sent.update(text=text, voice=voice_id)
        return {"audio_base64": base64.b64encode(pcm).decode(), "alignment": alignment(text, 0.1)}

    monkeypatch.setattr(tts.ElevenLabsBackend, "_request", fake_request)
    backend = tts.get_backend("elevenlabs")
    seconds, words = backend.synthesize_words("Hi there friend.", tmp_path / "a.wav", "voice-123")
    assert sent == {"text": "Hi there friend.", "voice": "voice-123"}
    assert seconds == pytest.approx(1.0)
    assert sf.info(str(tmp_path / "a.wav")).samplerate == 24000
    assert [w.word for w in words] == ["Hi", "there", "friend."]


def test_no_key_or_no_voice_is_a_clear_error(monkeypatch, tmp_path):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="ELEVENLABS_API_KEY"):
        tts.ElevenLabsBackend()
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    with pytest.raises(RuntimeError, match="elevenlabs_voice"):
        tts.ElevenLabsBackend().synthesize_words("Hi.", tmp_path / "a.wav", None)


def cast(**eleven) -> Cast:
    return Cast.model_validate({
        "explainer": {"name": "Peter", "image": "p.png", "voice": "am_michael", "side": "right",
                      "elevenlabs_voice": eleven.get("explainer")},
        "peer": {"name": "Stewie", "image": "s.png", "voice": "bm_george", "side": "left",
                 "elevenlabs_voice": eleven.get("peer")},
    })


def test_the_cast_speaks_in_its_elevenlabs_voices_only_for_elevenlabs():
    c = cast(explainer="E1", peer="P1")
    assert c.voice_for("explainer") == "am_michael" and c.voice_for("peer", "kokoro") == "bm_george"
    assert c.voice_for("explainer", "elevenlabs") == "E1" and c.voice_for("peer", "elevenlabs") == "P1"
    with pytest.raises(CastError, match="Stewie has no elevenlabs_voice"):
        cast(explainer="E1").voice_for("peer", "elevenlabs")


def test_elevenlabs_videos_do_not_wait_for_each_others_voices(monkeypatch, tmp_path):
    """Kokoro speaks one video at a time (_SYNTH_LOCK); ElevenLabs' voices run on its servers, so a second video
    speaks while the first is still speaking."""
    monkeypatch.delenv("SYLLABYTE_TTS_PARALLEL", raising=False)
    both_in = threading.Barrier(2, timeout=5)

    def fake_segments(script, audio_dir, backend_name, on_segment=None, *rest, **kw):
        both_in.wait()  # only returns once both videos are speaking at the same time
        return []

    monkeypatch.setattr(tts, "_synthesize_segments", fake_segments)
    errors = []

    def video(n):
        try:
            tts.synthesize_segments(None, tmp_path / str(n), backend_name="elevenlabs")
        except Exception as e:  # a broken barrier: the second video waited for the first
            errors.append(e)

    threads = [threading.Thread(target=video, args=(n,)) for n in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []


class FakeVoices:
    """A backend that writes 1 s of silence per line and records which engine spoke it; ElevenLabs refuses from
    line `fail_at` on (as when its credits run out)."""

    def __init__(self, name, spoken, fail_at=None, out_of_credits=True):
        self.name, self.spoken, self.fail_at, self.out_of_credits = name, spoken, fail_at, out_of_credits

    def synthesize_words(self, text, path, voice=None):
        if self.name == "elevenlabs" and self.fail_at is not None and len(self.spoken) >= self.fail_at:
            raise tts.ElevenLabsError("ElevenLabs is out of credits (HTTP 401: quota_exceeded)",
                                      out_of_credits=self.out_of_credits)
        self.spoken.append(self.name)
        path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(path), np.zeros(24000, dtype="float32"), 24000)
        return 1.0, tts.estimate_words(text, 1.0)


def script_of(n_segments, beats_each=2):
    from syllabyte_common.models import Script

    return Script.model_construct(segments=[
        type("Seg", (), {"beats": [type("Beat", (), {"narration": f"line {i}-{j}"})() for j in range(beats_each)]})()
        for i in range(n_segments)
    ])


@pytest.fixture
def fake_engines(monkeypatch):
    spoken: list[str] = []
    state = {"fail_at": None, "out_of_credits": True}
    monkeypatch.setattr(tts, "_synthesize_beat", lambda backend, text, path, voice: backend.synthesize_words(text, path, voice)[1])
    monkeypatch.setattr(tts, "get_backend", lambda name: FakeVoices(name, spoken, state["fail_at"], state["out_of_credits"]))
    monkeypatch.setattr(tts, "_ELEVENLABS_OUT_SINCE", None)
    monkeypatch.setattr(tts, "_BEAT_CACHE_MAX", 0)  # each line spoken, not reused: the fakes share one class name
    tts._BEAT_CACHE.clear()
    return spoken, state


def test_out_of_credits_mid_video_finishes_the_video_with_kokoro(fake_engines, tmp_path):
    spoken, state = fake_engines
    state["fail_at"] = 3  # refused on segment 1's second line
    seen = []
    audio = tts.synthesize_segments(script_of(3), tmp_path, "elevenlabs", on_segment=lambda i, a: seen.append(i))
    assert [a.segment_index for a in audio] == [0, 1, 2] and seen == [0, 1, 2]
    assert spoken == ["elevenlabs", "elevenlabs", "elevenlabs", "kokoro", "kokoro", "kokoro", "kokoro"]
    # the timeline runs on across the switch: segment 1 starts where segment 0 ended
    assert [(a.srt_start, a.srt_end) for a in audio] == [(0.0, pytest.approx(2.25)), (pytest.approx(2.25), pytest.approx(4.5)),
                                                         (pytest.approx(4.5), pytest.approx(6.75))]


def test_after_running_out_later_videos_go_straight_to_kokoro_for_a_while(fake_engines, tmp_path, monkeypatch):
    spoken, state = fake_engines
    state["fail_at"] = 0
    tts.synthesize_segments(script_of(1), tmp_path / "a", "elevenlabs")
    assert spoken == ["kokoro", "kokoro"]
    state["fail_at"] = None  # credits topped up, but not tried again until the rest is over
    tts.synthesize_segments(script_of(1), tmp_path / "b", "elevenlabs")
    assert spoken[2:] == ["kokoro", "kokoro"]
    monkeypatch.setattr(tts, "ELEVENLABS_RETRY_SECONDS", 0)
    tts.synthesize_segments(script_of(1), tmp_path / "c", "elevenlabs")
    assert spoken[4:] == ["elevenlabs", "elevenlabs"]


def test_an_outage_falls_back_for_that_video_only(fake_engines, tmp_path):
    spoken, state = fake_engines
    state.update(fail_at=0, out_of_credits=False)
    tts.synthesize_segments(script_of(1), tmp_path / "a", "elevenlabs")
    state["fail_at"] = None
    tts.synthesize_segments(script_of(1), tmp_path / "b", "elevenlabs")
    assert spoken == ["kokoro", "kokoro", "elevenlabs", "elevenlabs"]


def test_quota_answers_count_as_out_of_credits():
    assert tts._out_of_credits('{"detail":{"status":"quota_exceeded","message":"This request exceeds your quota"}}')
    assert not tts._out_of_credits('{"detail":{"status":"too_many_concurrent_requests"}}')
