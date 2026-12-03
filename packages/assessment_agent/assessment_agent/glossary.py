"""
Tap a term: the technical terms a video says, each with a short definition and the moments it is spoken, so the phone
can offer a definition while the term is on the student's ears (apps/mobile PlayerPage's term chips).

One model call picks the terms from the video's lines and defines them from the slides (`write_glossary`); code finds
when each is said from the voices' word timings (`spoken_words`, `place_terms`). Every term the lines use is offered,
whatever the viewer's level: a student who knows a term just doesn't tap it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, Field

from syllabyte_common.llm import DEFAULT_MODEL, structured, text_block
from syllabyte_common.models import KnowledgeUnit, RunManifest

Log = Callable[[str], None]

MAX_TERMS = 12
MAX_DEFINITION_WORDS = 40  # the card is read in a pause: longer is a paragraph, not a definition
MAX_TERM_CHARS = 40


class GlossaryEntry(BaseModel):
    term: str = Field(description="The term's usual name, e.g. 'central limit theorem'")
    said_as: list[str] = Field(description="Every wording the lines use for it, copied exactly from the lines")
    definition: str = Field(description="What it means, in at most 30 plain words")
    slide: int | None = Field(description="The slide that defines or uses it, or null")


class Glossary(BaseModel):
    terms: list[GlossaryEntry]


GLOSSARY_SYSTEM = f"""\
You write the glossary for a short teaching video. While watching, a student can tap a technical term to read what it \
means, so the glossary must cover every technical term the video's lines say that a student new to the subject might \
not know: the names of concepts, theorems, methods, distributions, data structures, and symbols said as words \
("sigma squared" when it names the variance). Leave out everyday words and the characters' slang.

For each term:
- term: its usual name.
- said_as: every wording the lines use for it, each copied exactly as it appears in the lines (the same words in the \
same order, case aside), shortest wording included ("CLT" as well as "central limit theorem" if both are said). A \
wording not in the lines is useless: the student taps the term when they hear it.
- definition: what it means, in at most 30 words a first-year student understands, agreeing with the slides. Don't \
define a term with itself, and don't explain the whole video. Plain text, no LaTeX or $: write symbols in words or \
as Unicode (σ², μ, √n).
- slide: the number of the slide that defines or uses it, or null if no slide does.

At most {MAX_TERMS} terms, most important first."""


def write_glossary(
    ku: KnowledgeUnit, script: dict, slides_text: str, *, model: str = DEFAULT_MODEL, manifest: RunManifest | None = None,
) -> list[GlossaryEntry]:
    """The model's glossary for this video's lines, from the slides they rest on (text only: a definition needs the
    words, not the pictures)."""
    lines = "\n".join(b["narration"] for seg in script["segments"] for b in seg.get("beats") or [] if b.get("narration"))
    content = (f"=== TOPIC ===\n{ku.title}: {ku.summary}\n\n=== SLIDES ===\n{slides_text or '(none)'}\n\n"
               f"=== THE VIDEO'S LINES ===\n{lines}\n\nWrite the glossary now.")
    out = structured(schema=Glossary, content=[text_block(content)], system=GLOSSARY_SYSTEM, stage="glossary",
                     ku_id=ku.id, model=model, max_tokens=4000, manifest=manifest, effort="low")
    return out.terms


# ---- when each term is said ------------------------------------------------------------------------------------------

def _tokens(text: str) -> list[str]:
    """Words compared without case, punctuation or a plural s, a hyphenated word as its parts ("moment-generating")."""
    out = []
    for raw in re.split(r"[\s\-–—/]+", text.lower()):
        w = re.sub(r"[^\w'²³]", "", raw).replace("'", "")
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        if w:
            out.append(w)
    return out


Word = tuple[str, float, float]  # a spoken word, and when it starts and ends in the video (seconds)


def spoken_words(ku_dir: str | Path) -> list[Word]:
    """Every spoken word and its time in the video, from the voices' word timings (audio/segment_audio.json): each
    beat starts where the one before it ended, from its segment's start. A segment without word timings has none."""
    items = json.loads((Path(ku_dir) / "audio" / "segment_audio.json").read_text())["items"]
    out: list[Word] = []
    for a in sorted(items, key=lambda a: a["segment_index"]):
        start = a["srt_start"]
        for duration, words in zip(a.get("beat_durations") or [], a.get("beat_words") or []):
            out.extend((w["word"], round(start + w["start"], 3), round(start + w["end"], 3)) for w in words)
            start += duration
    return out


def words_from_transcript(transcript: list[dict], duration: float) -> list[Word]:
    """Each line's words spread evenly over its time, for a video whose word timings were not kept (one made before
    terms were added): close enough to show a term's chip while its line is spoken."""
    out: list[Word] = []
    for i, row in enumerate(transcript):
        end = transcript[i + 1]["t"] if i + 1 < len(transcript) else duration
        words = row["narration"].split()
        step = (end - row["t"]) / max(1, len(words))
        out.extend((w, round(row["t"] + k * step, 3), round(row["t"] + (k + 1) * step, 3)) for k, w in enumerate(words))
    return out


def _clean_definition(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("$", "")).strip()


def place_terms(entries: list[GlossaryEntry], words: list[Word], *, slides: set[int] | None = None,
                log: Log | None = None) -> list[dict]:
    """The phone's terms: each entry the lines actually say, with the [start, end] of every time it is said, in the
    order they are first said. A wording is matched whole, longest first, and a word names one term at most; an entry
    never said, without a usable definition, or named twice is left out (logged)."""
    say = log or (lambda _m: None)
    flat: list[tuple[str, float, float]] = []
    for w, s, e in words:
        flat.extend((t, s, e) for t in _tokens(w))
    stems = [t for t, _s, _e in flat]
    taken = [False] * len(flat)
    found: dict[int, list[list[float]]] = {}
    seen: set[str] = set()
    usable: list[tuple[int, GlossaryEntry]] = []
    for i, e in enumerate(entries):
        definition = _clean_definition(e.definition)
        key = e.term.strip().lower()
        if not definition or not key or len(e.term) > MAX_TERM_CHARS or key in seen:
            say(f"glossary: left out {e.term!r} (no definition, too long a name, or named twice)")
            continue
        if len(definition.split()) > MAX_DEFINITION_WORDS:
            say(f"glossary: left out {e.term!r}: its definition runs {len(definition.split())} words")
            continue
        seen.add(key)
        usable.append((i, e))
    phrases = sorted(
        ((i, p) for i, e in usable for p in {tuple(_tokens(s)) for s in [*e.said_as, e.term]} if p),
        key=lambda ip: -len(ip[1]),
    )
    for i, phrase in phrases:
        n = len(phrase)
        for k in range(len(flat) - n + 1):
            if tuple(stems[k: k + n]) == phrase and not any(taken[k: k + n]):
                taken[k: k + n] = [True] * n
                found.setdefault(i, []).append([flat[k][1], flat[k + n - 1][2]])
    out = []
    for i, e in usable:
        if i not in found:
            say(f"glossary: left out {e.term!r}: the lines never say it")
            continue
        spans = sorted(found[i])
        slide = e.slide if e.slide is not None and (slides is None or e.slide in slides) else None
        out.append({"term": e.term.strip(), "definition": _clean_definition(e.definition), "slide": slide, "spans": spans})
    return sorted(out, key=lambda t: t["spans"][0][0])


__all__ = ["Glossary", "GlossaryEntry", "place_terms", "spoken_words", "words_from_transcript", "write_glossary"]
