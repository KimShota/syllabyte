"""Hear ElevenLabs voices for the two characters before choosing them (cast.json elevenlabs_voice).

    uv run python scripts/elevenlabs_voice_samples.py                 list the voices this account can use
    uv run python scripts/elevenlabs_voice_samples.py ID ...          each voice reads one line: samples/<name>.wav
    uv run python scripts/elevenlabs_voice_samples.py --pair EXPLAINER_ID PEER_ID
                                                                      a short dialogue in the two voices, as in a video

Needs ELEVENLABS_API_KEY (in .env). Writes to runs/elevenlabs-samples/ and prints each clip's length, how long
ElevenLabs took and the characters it spent. Model: SYLLABYTE_ELEVENLABS_MODEL (default eleven_multilingual_v2).
"""

from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf
from dotenv import load_dotenv

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "packages" / "animation_agent"))
sys.path.insert(0, str(REPO / "packages" / "common"))

OUT = REPO / "runs" / "elevenlabs-samples"
ONE_LINE = "Okay so a random variable is just a number that comes out of a random experiment, nothing scarier than that."
DIALOGUE = [  # (who, line): the explainer and the peer, as in a video's lines
    ("explainer", "Okay so the variance tells you how far the values usually land from the mean."),
    ("peer", "Wait, so if the variance is small, everything stays bunched up near the mean?"),
    ("explainer", "Exactly. And Chebyshev's inequality puts a number on how rarely they wander far away."),
    ("peer", "Hold on, does that work for any distribution, or only the normal one?"),
    ("explainer", "Any distribution with a finite variance. That's why it's so useful."),
]


def list_voices() -> None:
    import httpx

    r = httpx.get("https://api.elevenlabs.io/v1/voices", headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"]},
                  timeout=30)
    r.raise_for_status()
    for v in sorted(r.json()["voices"], key=lambda v: v.get("name", "")):
        labels = v.get("labels") or {}
        about = ", ".join(str(labels[k]) for k in ("gender", "age", "accent", "description", "use_case") if labels.get(k))
        print(f"{v['voice_id']}  {v.get('name', '?'):<28} {about}")
    print("\nNext: uv run python scripts/elevenlabs_voice_samples.py <id> <id> ...  (each reads one line)")


def safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-") or "voice"


def speak(backend, text: str, voice_id: str, path: Path) -> float:
    start = time.monotonic()
    seconds, words = backend.synthesize_words(text, path, voice_id)
    print(f"  {path.name}: {seconds:.1f} s of speech in {time.monotonic() - start:.1f} s, {len(text)} characters, "
          f"{len(words)} timed words")
    return seconds


def main() -> None:
    load_dotenv(REPO / ".env")
    if not os.environ.get("ELEVENLABS_API_KEY", "").strip():
        sys.exit("Set ELEVENLABS_API_KEY in .env first.")
    args = sys.argv[1:]
    if not args:
        list_voices()
        return
    from animation_agent.tts import SPEAKER_GAP_SECONDS, ElevenLabsBackend

    backend = ElevenLabsBackend()
    OUT.mkdir(parents=True, exist_ok=True)
    print(f"model {backend.model}; clips in {OUT}")
    if args[0] == "--pair":
        if len(args) != 3:
            sys.exit("usage: --pair EXPLAINER_VOICE_ID PEER_VOICE_ID")
        explainer, peer = args[1], args[2]
        voices = {"explainer": explainer, "peer": peer}
        chunks, rate = [], ElevenLabsBackend.SAMPLE_RATE
        for j, (who, line) in enumerate(DIALOGUE):
            path = OUT / f"pair-line{j}.wav"
            speak(backend, line, voices[who], path)
            audio, rate = sf.read(str(path), dtype="float32")
            chunks += [audio, np.zeros(int(SPEAKER_GAP_SECONDS * rate), dtype="float32")]
            path.unlink()
        out = OUT / f"dialogue-{safe(explainer)}-{safe(peer)}.wav"
        sf.write(str(out), np.concatenate(chunks), rate)
        print(f"dialogue: {out}")
        return
    for voice_id in args:
        speak(backend, ONE_LINE, voice_id, OUT / f"{safe(voice_id)}.wav")


if __name__ == "__main__":
    main()
