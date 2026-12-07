"""
Text-to-speech backends — Component 4 (Animation Agent), Week-1 scope.

Three interchangeable backends, selected with --tts on the CLI:
  - "kokoro" (default): Kokoro-82M, local, offline, no API key, good
    quality. Runs on CPU fine for short clips.
  - "say": macOS's built-in `say` command — zero-install fallback, lower
    quality, useful if Kokoro/espeak-ng aren't set up yet.
  - "elevenlabs": highest quality, requires ELEVENLABS_API_KEY and the
    `elevenlabs` extra (`uv sync --extra elevenlabs`).

Each backend implements synthesize(text, out_wav_path, voice=None) ->
duration_seconds. Kokoro also gives each word's timing (synthesize_words),
which the burned-in captions of dialogue videos follow; for the other
backends the timings are estimated from word length. In a dialogue script
each beat is read in its speaker's voice (syllabyte_common/cast.py).
Audio is synthesized BEFORE animation, one clip per beat (sentence): each
beat's duration is what that beat's animations are padded to fill (see
layout.GridLayoutScene.end_beat), so audio/video sync is driven by
narration length, sentence by sentence, not the other way around.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Protocol

import soundfile as sf

from syllabyte_common.models import DialogueScript, Script, Segment, SegmentAudio, WordTiming

KOKORO_SAMPLE_RATE = 24000
DEFAULT_KOKORO_VOICE = "af_heart"
# Silence between beats (sentences) within a segment: a natural pause, and
# a moment for the viewer to take in the visual before the next one starts.
BEAT_GAP_SECONDS = 0.25
# In a dialogue, the pause when the other character starts talking: short, so the back-and-forth stays snappy.
SPEAKER_GAP_SECONDS = 0.12
# After the peer's predict question: the video pauses there for the viewer to answer it (the checkpoint,
# ui_manifest.checkpoint_times), and the app finds the pause time on a 0.25 s tick, up to half a second of video at
# double speed. The silence keeps that overshoot clear of the answer's first word and picture.
QUESTION_GAP_SECONDS = 1.0

_kokoro_pipelines: dict[str, object] = {}  # one per accent; loading the model takes a few seconds


class TTSBackend(Protocol):
    def synthesize(self, text: str, out_wav_path: Path, voice: str | None = None) -> float: ...


def estimate_words(text: str, duration: float) -> list[WordTiming]:
    """Word timings spread over `duration` in proportion to each word's length: for backends that give none."""
    words = text.split()
    total = sum(len(w) for w in words) or 1
    timings, t = [], 0.0
    for w in words:
        end = t + duration * len(w) / total
        timings.append(WordTiming(word=w, start=t, end=end))
        t = end
    return timings


def _attach_punctuation(tokens: list[tuple[str, float | None, float | None]]) -> list[WordTiming]:
    """Kokoro's tokens with punctuation joined onto the word before it ("Peter" + "," -> "Peter,"), and tokens
    without a timestamp given the previous token's end."""
    words: list[WordTiming] = []
    last_end = 0.0
    for text, start, end in tokens:
        start = last_end if start is None else start
        end = start if end is None else end
        if words and not any(ch.isalnum() for ch in text):
            words[-1].word += text
            words[-1].end = max(words[-1].end, end)
        elif text.strip():
            words.append(WordTiming(word=text, start=start, end=end))
        last_end = end
    return words


def parallel_voices() -> bool:
    """Whether videos speak their lines at the same time (SYLLABYTE_TTS_PARALLEL=on). Off by default: one video's whole
    narration at a time. On the 4-core worker (deploy/worker/tts_bench.py, 2026-12-07) speaking three videos at once
    made the same speech per second (2.9 vs 2.9-3.2 s/s: the cores were already full) but held back the first video's
    voice until all three were done (52 s instead of 20 s). It may pay off on a machine with more cores than one line
    uses; measure with tts_bench.py first."""
    return os.environ.get("SYLLABYTE_TTS_PARALLEL", "off").strip().lower() == "on"


# Turning text into sounds (Kokoro's English G2P: misaki, spaCy and espeak-ng for unknown words) isn't thread-safe:
# two threads starting it together aborted the process. It is quick next to the voice model, so only it, the
# pipelines' creation and their voice caches go one thread at a time; the model then speaks for several lines at once
# (it keeps no state between calls).
_TEXT_LOCK = threading.RLock()


def _set_torch_threads() -> None:
    """SYLLABYTE_TTS_THREADS: how many cores one line's voice may use (PyTorch's default is all of them, which three
    videos speaking at once would fight over)."""
    n = os.environ.get("SYLLABYTE_TTS_THREADS", "").strip()
    if n.isdigit() and int(n) > 0:
        import torch

        torch.set_num_threads(int(n))


class KokoroBackend:
    def __init__(self, voice: str = DEFAULT_KOKORO_VOICE):
        self.voice = voice

    @staticmethod
    def _pipeline(voice: str):
        # A Kokoro voice id starts with its accent's language code ("a" American, "b" British).
        lang_code = voice[0]
        with _TEXT_LOCK:
            if lang_code not in _kokoro_pipelines:
                from kokoro import KPipeline

                _set_torch_threads()
                # one model for every accent: each pipeline loaded its own copy (the cast speaks American and British)
                shared = next((p.model for p in _kokoro_pipelines.values() if p.model is not None), True)
                _kokoro_pipelines[lang_code] = KPipeline(lang_code=lang_code, repo_id="hexgrad/Kokoro-82M", model=shared)
            return _kokoro_pipelines[lang_code]

    @staticmethod
    def _results(pipe, text: str, voice: str):
        """What `pipe(text, voice=voice)` yields, with the text-to-sounds step under _TEXT_LOCK and the voice model
        outside it. English only (the cast's voices); another language goes through Kokoro whole, under the lock."""
        from kokoro import KPipeline

        if pipe.lang_code not in "ab":
            with _TEXT_LOCK:
                yield from list(pipe(text, voice=voice))
            return
        with _TEXT_LOCK:
            pack = pipe.load_voice(voice).to(pipe.model.device)
            pieces = []
            for i, graphemes in enumerate(re.split(r"\n+", text.strip())):  # Kokoro's own split_pattern
                if not graphemes.strip():
                    continue
                _, tokens = pipe.g2p(graphemes)
                pieces += [(i, gs, ps[:510], tks) for gs, ps, tks in pipe.en_tokenize(tokens) if ps]
        for i, gs, ps, tks in pieces:
            output = KPipeline.infer(pipe.model, ps, pack, 1)
            if output.pred_dur is not None:
                KPipeline.join_timestamps(tks, output.pred_dur)
            yield KPipeline.Result(graphemes=gs, phonemes=ps, tokens=tks, output=output, text_index=i)

    def synthesize_words(self, text: str, out_wav_path: Path, voice: str | None = None) -> tuple[float, list[WordTiming]]:
        import numpy as np

        voice = voice or self.voice
        chunks, tokens = [], []
        offset = 0.0
        pipe = self._pipeline(voice)
        results = self._results(pipe, text, voice) if parallel_voices() else pipe(text, voice=voice)
        for result in results:
            if result.audio is None:
                continue
            audio = result.audio.numpy()
            for tok in result.tokens or []:
                start = None if tok.start_ts is None else offset + tok.start_ts
                end = None if tok.end_ts is None else offset + tok.end_ts
                tokens.append((tok.text, start, end))
            chunks.append(audio)
            offset += len(audio) / KOKORO_SAMPLE_RATE
        audio = np.concatenate(chunks) if len(chunks) > 1 else chunks[0]
        out_wav_path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(out_wav_path), audio, KOKORO_SAMPLE_RATE)
        duration = len(audio) / KOKORO_SAMPLE_RATE
        words = _attach_punctuation(tokens)
        return duration, words if words else estimate_words(text, duration)

    def synthesize(self, text: str, out_wav_path: Path, voice: str | None = None) -> float:
        return self.synthesize_words(text, out_wav_path, voice)[0]


class SayBackend:
    """macOS `say` -> AIFF -> ffmpeg -> WAV. Zero extra installs."""

    def __init__(self, voice: str = "Samantha"):
        self.voice = voice
        if shutil.which("say") is None:
            raise RuntimeError("`say` is only available on macOS")
        if shutil.which("ffmpeg") is None:
            raise RuntimeError("ffmpeg is required to convert `say`'s AIFF output to WAV")

    def synthesize(self, text: str, out_wav_path: Path, voice: str | None = None) -> float:
        # `voice` is a Kokoro id, which `say` doesn't have: both characters get this backend's voice.
        out_wav_path.parent.mkdir(parents=True, exist_ok=True)
        aiff_path = out_wav_path.with_suffix(".aiff")
        subprocess.run(["say", "-v", self.voice, "-o", str(aiff_path), text], check=True)
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(aiff_path), str(out_wav_path)],
            check=True, capture_output=True,
        )
        aiff_path.unlink(missing_ok=True)
        info = sf.info(str(out_wav_path))
        return info.frames / info.samplerate


ELEVENLABS_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps"
# eleven_multilingual_v2: ElevenLabs' most natural long-form voice ($0.08 per 1,000 characters on 2026-12-07);
# eleven_flash_v2_5 is about half the price and faster, a little flatter. SYLLABYTE_ELEVENLABS_MODEL picks another.
DEFAULT_ELEVENLABS_MODEL = "eleven_multilingual_v2"


def elevenlabs_words(alignment: dict | None, text: str, duration: float) -> list[WordTiming]:
    """Each word's timing from ElevenLabs' per-character alignment (characters with their start and end seconds):
    a word runs from its first character's start to its last character's end, punctuation included, like Kokoro's
    words after _attach_punctuation. Without an alignment, estimated from word length."""
    if not alignment or not alignment.get("characters"):
        return estimate_words(text, duration)
    words: list[WordTiming] = []
    current, start, end = "", 0.0, 0.0
    for ch, s, e in zip(alignment["characters"], alignment["character_start_times_seconds"],
                        alignment["character_end_times_seconds"]):
        if ch.isspace():
            if current:
                words.append(WordTiming(word=current, start=start, end=end))
            current = ""
            continue
        if not current:
            start = s
        current += ch
        end = e
    if current:
        words.append(WordTiming(word=current, start=start, end=end))
    return words or estimate_words(text, duration)


class ElevenLabsError(RuntimeError):
    def __init__(self, message: str, out_of_credits: bool = False):
        super().__init__(message)
        self.out_of_credits = out_of_credits


def _out_of_credits(body: str) -> bool:
    """ElevenLabs' answer when the account's credits (or the key's credit limit) are used up: its error names the
    quota or the credits (e.g. "quota_exceeded")."""
    body = body.lower()
    return "quota" in body or "credit" in body


class ElevenLabsBackend:
    """ElevenLabs over its HTTP API (no SDK needed): each line's audio and every character's timing in one call, so
    the dialogue's captions follow the words as Kokoro's do. Needs ELEVENLABS_API_KEY. `voice` is an ElevenLabs voice
    id: the cast's `elevenlabs_voice` (syllabyte_common/cast.py). It runs on ElevenLabs' servers, so it needs no
    lock and leaves this machine's cores to the animation."""

    SAMPLE_RATE = 24000  # pcm_24000: raw 16-bit mono, allowed on every plan

    def __init__(self, voice_id: str | None = None):
        self.api_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
        if not self.api_key:
            raise RuntimeError("ELEVENLABS_API_KEY is not set")
        self.voice_id = voice_id
        self.model = os.environ.get("SYLLABYTE_ELEVENLABS_MODEL", "").strip() or DEFAULT_ELEVENLABS_MODEL

    def _request(self, text: str, voice_id: str) -> dict:
        import time

        import httpx

        last = None
        for attempt in range(6):  # 429 (more at once than the plan allows: Free is low) and 5xx: wait, up to ~1 min
            try:
                r = httpx.post(
                    ELEVENLABS_URL.format(voice_id=voice_id),
                    params={"output_format": f"pcm_{self.SAMPLE_RATE}"},
                    headers={"xi-api-key": self.api_key},
                    json={"text": text, "model_id": self.model},
                    timeout=60,
                )
            except httpx.TransportError as e:
                last = f"{type(e).__name__}: {e}"
            else:
                if r.status_code == 200:
                    return r.json()
                last = f"HTTP {r.status_code}: {r.text[:300]}"
                if _out_of_credits(r.text):  # waiting won't help: the account needs credits
                    raise ElevenLabsError(f"ElevenLabs is out of credits ({last})", out_of_credits=True)
                if r.status_code != 429 and r.status_code < 500:
                    break
            time.sleep(2 ** attempt)
        raise ElevenLabsError(f"ElevenLabs couldn't speak a line ({last})")

    def synthesize_words(self, text: str, out_wav_path: Path, voice: str | None = None) -> tuple[float, list[WordTiming]]:
        import base64

        import numpy as np

        voice_id = voice or self.voice_id
        if not voice_id:
            raise RuntimeError("no ElevenLabs voice: set elevenlabs_voice for both characters in the cast file")
        data = self._request(text, voice_id)
        pcm = base64.b64decode(data["audio_base64"])
        audio = np.frombuffer(pcm, dtype="<i2").astype("float32") / 32768.0
        out_wav_path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(out_wav_path), audio, self.SAMPLE_RATE)
        duration = len(audio) / self.SAMPLE_RATE
        return duration, elevenlabs_words(data.get("alignment"), text, duration)

    def synthesize(self, text: str, out_wav_path: Path, voice: str | None = None) -> float:
        return self.synthesize_words(text, out_wav_path, voice)[0]


def get_backend(name: str) -> TTSBackend:
    if name == "kokoro":
        return KokoroBackend()
    if name == "say":
        return SayBackend()
    if name == "elevenlabs":
        return ElevenLabsBackend()
    raise ValueError(f"Unknown TTS backend: {name!r}")


# --------------------------------------------------------------------------
# Segment-level orchestration
# --------------------------------------------------------------------------


def _synthesize_beat(backend: TTSBackend, text: str, path: Path, voice: str | None) -> list[WordTiming]:
    if isinstance(backend, (KokoroBackend, ElevenLabsBackend)):
        return backend.synthesize_words(text, path, voice)[1]
    return estimate_words(text, backend.synthesize(text, path, voice))


# Each line's audio by (backend, voice, words): a script whose lines changed after its voices started (the line
# check rewrote one) is spoken again only where it changed.
_BEAT_CACHE: dict[tuple, tuple] = {}
_BEAT_CACHE_MAX = 400
_BEAT_CACHE_LOCK = threading.Lock()  # several videos speak at once


def _synthesize_beats(
    backend: TTSBackend, seg: Segment, wav_path: Path,
    voices: list[str | None] | None = None, gaps: list[float] | None = None,
) -> tuple[list[float], list[list[WordTiming]]]:
    """Synthesizes each beat's sentence as its own clip (in `voices[j]`, when
    given), then joins them, with `gaps[j]` seconds of silence after beat j
    (BEAT_GAP_SECONDS by default; none after the last), into one segment WAV.
    Returns each beat's duration, gap included, so the scene can end beat
    N's animations exactly when sentence N finishes, and each beat's word
    timings from the start of that beat."""
    import numpy as np

    chunks, durations, words = [], [], []
    sample_rate = None
    for j, beat in enumerate(seg.beats):
        voice = voices[j] if voices else None
        key = (type(backend).__name__, voice, beat.narration)
        with _BEAT_CACHE_LOCK:
            cached = _BEAT_CACHE.get(key)
        if cached is not None:  # spoken already (the voices start before the line check; it rewrites few lines)
            audio, sample_rate, beat_words = cached
            words.append(beat_words)
        else:
            beat_path = wav_path.with_name(f"{wav_path.stem}_beat_{j}.wav")
            words.append(_synthesize_beat(backend, beat.narration, beat_path, voice))
            audio, sample_rate = sf.read(str(beat_path), dtype="float32")
            beat_path.unlink(missing_ok=True)
            with _BEAT_CACHE_LOCK:
                _BEAT_CACHE[key] = (audio, sample_rate, words[-1])
                while len(_BEAT_CACHE) > _BEAT_CACHE_MAX:
                    _BEAT_CACHE.pop(next(iter(_BEAT_CACHE)))
        if j < len(seg.beats) - 1:
            gap_seconds = gaps[j] if gaps else BEAT_GAP_SECONDS
            gap = np.zeros((int(gap_seconds * sample_rate), *audio.shape[1:]), dtype="float32")
            audio = np.concatenate([audio, gap])
        chunks.append(audio)
        durations.append(len(audio) / sample_rate)
    wav_path.parent.mkdir(parents=True, exist_ok=True)  # every line may have come from the cache
    sf.write(str(wav_path), np.concatenate(chunks), sample_rate)
    return durations, words


def _dialogue_voices_and_gaps(script: DialogueScript, i: int, backend_name: str = "kokoro") -> tuple[list[str], list[float]]:
    """Segment i's beats in their speakers' voices (for ElevenLabs, the cast's elevenlabs_voice), with a short pause
    where the other character takes over."""
    from syllabyte_common.cast import load_cast

    cast = load_cast()
    beats = script.segments[i].beats
    voices = [cast.voice_for(b.speaker, backend_name) for b in beats]
    gaps = [
        QUESTION_GAP_SECONDS if b.step == "predict"
        else SPEAKER_GAP_SECONDS if j + 1 < len(beats) and beats[j + 1].speaker != b.speaker else BEAT_GAP_SECONDS
        for j, b in enumerate(beats)
    ]
    return voices, gaps


# Unless SYLLABYTE_TTS_PARALLEL=on (then only _TEXT_LOCK): one video's whole narration at a time per process, which
# also gets each video its voice sooner on a machine whose cores one video already fills. Kokoro's phonemizer
# (espeak-ng) isn't thread-safe, and two threads initialising it at once aborted the whole process (seen with two
# video_jobs workers starting their voices together).
_SYNTH_LOCK = threading.Lock()


_WARM: set[tuple[str, str]] = set()


def _offline_if_cached(repo_id: str = "hexgrad/Kokoro-82M") -> None:
    """Skips the Hub's network checks once Kokoro's model is cached: each voice file's first use in a process
    asked the Hub over HTTP (about 5 s of HEAD requests per video, runs/picture-p2 timing)."""
    import os

    try:
        from huggingface_hub import constants, try_to_load_from_cache

        if isinstance(try_to_load_from_cache(repo_id, "config.json"), str):
            os.environ["HF_HUB_OFFLINE"] = "1"
            constants.HF_HUB_OFFLINE = True
    except Exception:  # best effort: online still works
        pass


def warm_voices(voices: list[str], backend_name: str = "kokoro") -> None:
    """Loads the voice model, its phonemizer and each voice by speaking one short word in it, so the narration
    starts speaking at once when the lines are ready (in a timed run the model, its files and its phonemizer took
    about 8 s of the voices' 19 s). Under the text lock (the synthesis lock when voices aren't parallel), so a
    synthesis that starts meanwhile waits for the model and phonemizer to be loaded."""
    if backend_name != "kokoro":
        return
    with (_TEXT_LOCK if parallel_voices() else _SYNTH_LOCK):
        _offline_if_cached()
        backend = get_backend(backend_name)
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            for v in dict.fromkeys(voices):
                if ("kokoro", v) in _WARM:
                    continue
                try:
                    backend.synthesize_words("Hi.", Path(tmp) / "warm.wav", voice=v)
                    _WARM.add(("kokoro", v))
                except Exception as e:  # the real synthesis reports any problem
                    print(f"[tts] warming voice {v} failed: {e}", flush=True)


def start_warming(voices: list[str], backend_name: str = "kokoro") -> threading.Thread:
    """warm_voices in a background thread (while the storyboard is planned and written)."""
    t = threading.Thread(target=warm_voices, args=(voices, backend_name), daemon=True, name="warm-voices")
    t.start()
    return t


def synthesize_segments(
    script: Script, audio_dir: Path, backend_name: str = "kokoro", on_segment=None,
) -> list[SegmentAudio]:
    """Every segment's narration. `on_segment(i, audio)` is called as each one is done, so its render can start
    while the rest are spoken. One video speaks at a time unless SYLLABYTE_TTS_PARALLEL=on (parallel_voices), or the
    voice is ElevenLabs' (its servers speak, so videos needn't wait for each other)."""
    if backend_name == "elevenlabs":
        return _synthesize_with_fallback(script, audio_dir, on_segment)
    if parallel_voices():
        return _synthesize_segments(script, audio_dir, backend_name, on_segment)
    with _SYNTH_LOCK:
        return _synthesize_segments(script, audio_dir, backend_name, on_segment)


# When ElevenLabs said it was out of credits (time.monotonic()): until then plus ELEVENLABS_RETRY_SECONDS, videos
# speak with Kokoro without asking it, so a used-up account doesn't cost every line a refused call. After that
# ElevenLabs is asked again (the credits may have been topped up).
_ELEVENLABS_OUT_SINCE: float | None = None
ELEVENLABS_RETRY_SECONDS = 15 * 60


def _elevenlabs_resting() -> bool:
    import time

    return _ELEVENLABS_OUT_SINCE is not None and time.monotonic() - _ELEVENLABS_OUT_SINCE < ELEVENLABS_RETRY_SECONDS


def _synthesize_with_fallback(script: Script, audio_dir: Path, on_segment=None) -> list[SegmentAudio]:
    """ElevenLabs' voices, and Kokoro's for every segment from the one ElevenLabs couldn't speak (out of credits, a
    missing key, an outage after its retries): the video is made either way, its voices switching there. Kokoro
    speaks under _SYNTH_LOCK, as it does for its own videos."""
    global _ELEVENLABS_OUT_SINCE
    import time

    def kokoro(start: int, t: float) -> list[SegmentAudio]:
        if parallel_voices():
            return _synthesize_segments(script, audio_dir, "kokoro", on_segment, start, t)
        with _SYNTH_LOCK:
            return _synthesize_segments(script, audio_dir, "kokoro", on_segment, start, t)

    if _elevenlabs_resting():
        print("[tts] ElevenLabs was out of credits a little while ago: speaking this video with Kokoro", flush=True)
        return kokoro(0, 0.0)
    done: list[SegmentAudio] = []
    try:
        _synthesize_segments(script, audio_dir, "elevenlabs", on_segment, results=done)
        return done
    except Exception as e:  # noqa: BLE001  any failure: the video still gets its voices, from Kokoro
        if getattr(e, "out_of_credits", False):
            _ELEVENLABS_OUT_SINCE = time.monotonic()
        print(f"[tts] {e}: speaking segment {len(done)} on with Kokoro", flush=True)
        return done + kokoro(len(done), done[-1].srt_end if done else 0.0)


def _synthesize_segments(
    script: Script, audio_dir: Path, backend_name: str, on_segment=None, start: int = 0, t: float = 0.0,
    results: list[SegmentAudio] | None = None,
) -> list[SegmentAudio]:
    """Segments `start` on (the narration so far ending at `t` seconds), each appended to `results` as it is done."""
    backend = get_backend(backend_name)
    results = [] if results is None else results
    for i, seg in enumerate(script.segments):
        if i < start:
            continue
        wav_path = audio_dir / f"seg_{i}.wav"
        voices, gaps = (_dialogue_voices_and_gaps(script, i, backend_name) if isinstance(script, DialogueScript)
                        else (None, None))
        beat_durations, beat_words = _synthesize_beats(backend, seg, wav_path, voices, gaps)
        duration = sum(beat_durations)
        results.append(
            SegmentAudio(
                segment_index=i,
                wav_path=str(wav_path),
                duration_seconds=duration,
                srt_start=t,
                srt_end=t + duration,
                beat_durations=beat_durations,
                beat_words=beat_words,
            )
        )
        t += duration
        if on_segment is not None:
            on_segment(i, results[-1])
    return results


def concat_wavs(segment_audios: list[SegmentAudio], out_path: Path) -> Path:
    """Concatenate segment WAVs into one narration track via ffmpeg's
    concat demuxer (all Kokoro/say/ElevenLabs outputs share sample format,
    so a simple concat is safe)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    list_file = out_path.with_suffix(".txt")
    list_file.write_text(
        "\n".join(f"file '{Path(sa.wav_path).resolve()}'" for sa in segment_audios)
    )
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(list_file), str(out_path)],
        check=True, capture_output=True,
    )
    list_file.unlink(missing_ok=True)
    return out_path


def _split_into_cues(text: str, start: float, end: float, max_chars: int = 42) -> list[tuple[float, float, str]]:
    """Split one segment's narration into SRT-sized cues, splitting at
    sentence boundaries and allotting time proportional to character count."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]
    if not sentences:
        return [(start, end, text)]

    total_chars = sum(len(s) for s in sentences)
    duration = end - start
    cues: list[tuple[float, float, str]] = []
    t = start
    for sentence in sentences:
        frac = len(sentence) / total_chars if total_chars else 1 / len(sentences)
        seg_end = t + duration * frac
        # Further wrap long sentences into <=max_chars chunks for on-screen legibility.
        words = sentence.split()
        line, lines = "", []
        for w in words:
            if len(line) + len(w) + 1 > max_chars:
                lines.append(line)
                line = w
            else:
                line = f"{line} {w}".strip()
        if line:
            lines.append(line)
        cues.append((t, seg_end, "\n".join(lines)))
        t = seg_end
    return cues


def _fmt_srt_time(seconds: float) -> str:
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    ms = int((s - int(s)) * 1000)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{ms:03d}"


def build_srt(script: Script, segment_audios: list[SegmentAudio], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    cue_num = 1
    for seg, sa in zip(script.segments, segment_audios):
        if len(sa.beat_durations) == len(seg.beats):
            # Exact per-sentence timing from the per-beat clips.
            cues, t = [], sa.srt_start
            for beat, duration in zip(seg.beats, sa.beat_durations):
                cues += _split_into_cues(beat.narration, t, t + duration)
                t += duration
        else:
            cues = _split_into_cues(seg.narration, sa.srt_start, sa.srt_end)
        for start, end, text in cues:
            lines.append(str(cue_num))
            lines.append(f"{_fmt_srt_time(start)} --> {_fmt_srt_time(end)}")
            lines.append(text)
            lines.append("")
            cue_num += 1
    out_path.write_text("\n".join(lines))
    return out_path


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", required=True, help="Text to synthesize")
    parser.add_argument("--backend", default="kokoro", choices=["kokoro", "say", "elevenlabs"])
    parser.add_argument("--out", default="/tmp/tts_demo.wav")
    args = parser.parse_args()

    backend = get_backend(args.backend)
    duration = backend.synthesize(args.demo, Path(args.out))
    print(f"Wrote {args.out} ({duration:.2f}s) via {args.backend}")
