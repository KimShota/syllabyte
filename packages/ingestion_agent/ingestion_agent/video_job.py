"""
The video job (plan/participant-ready-plan.md S2): one KU's video at one level, made for a course the server holds.

The server queues a `video` job for each video a student needs (apps/server/src/uploads.ts syncVideoJobs). This runs
the video pipeline (scripts/generate_shorts.py make_ku_video: script, voices, animation, assembly) on the KU's slides,
builds the data the phone needs besides the mp4 (assessment_agent/video_app_data.py: the manifest of spans and
transcript, three questions, a sentence frame, a claim per segment), sends the three files, and returns the rest for the
server to store. A KU's video is made once per course and level and shared by everyone with that course (U8).
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from animation_agent.ui_manifest import build_ui_manifest, checkpoint_position, source_slide_numbers
from assessment_agent.video_app_data import (
    balance_positions,
    generate_video_gen,
    position_offset,
    slides_material,
    video_claims,
    video_items,
    video_record,
)
from assessment_agent.glossary import place_terms, spoken_words, write_glossary
from curriculum_alignment_agent.deck_kus import UploadKU
from syllabyte_common.llm import CACHE_READ_SHARE, DEFAULT_MODEL, PRICE_PER_MTOK
from syllabyte_common.models import CourseCorpus, RunManifest, SlideDeck, SlideRef, with_correction

Log = Callable[[str], None]
# the files the server keeps for a video (apps/server/src/uploads.ts VIDEO_FILES), and where the pipeline wrote them
FILES = {"video.mp4": "final.mp4", "poster.jpg": "ui/poster.jpg", "captions.vtt": "ui/captions.vtt"}


def pipeline_make_video() -> Callable[..., Path | None]:
    """scripts/generate_shorts.make_ku_video, loaded from the repository's scripts folder (it is a script, not a package;
    scripts/video_jobs.py does the same)."""
    scripts = Path(__file__).resolve().parents[3] / "scripts"
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    from generate_shorts import make_ku_video  # noqa: PLC0415

    return make_ku_video


def video_terms(glossary: Callable[[], list], ku_dir: Path, slides: set[int], *, log: Log = print) -> list[dict]:
    """The terms to tap, placed at the moments they are said. A glossary that fails leaves the video without terms
    rather than without a video: they help, but the video teaches without them."""
    try:
        entries = glossary()
        terms = place_terms(entries, spoken_words(ku_dir), slides=slides, log=log)
    except Exception as e:  # noqa: BLE001
        log(f"video {Path(ku_dir).name}: no terms to tap ({type(e).__name__}: {e})")
        return []
    log(f"video {Path(ku_dir).name}: {len(terms)} terms to tap: {', '.join(t['term'] for t in terms)}")
    return terms


def run_video_job(
    payload: dict, deck: SlideDeck, work_dir: str | Path, upload: Callable[[str, Path], None], *, model: str = DEFAULT_MODEL,
    critic_model: str | None = None, manifest: RunManifest | None = None, log: Log = print,
    make_video: Callable[..., Path | None] | None = None, focus: str | None = None, dir_name: str | None = None,
) -> dict:
    """payload (apps/server/src/uploads.ts videoPayload): deck_id, ku (an UploadKU dict), level, emphasis (intuition,
    balanced or formal; missing = balanced: plan/explanation-emphasis-plan.md), tone (casual or academic; missing =
    casual: plan/dialogue-tone-plan.md), lecture_n, topic_id,
    short_title, course_name, syllabus_text, prereqs ({id, title, short_title} in the order the KU had at its first
    request). `deck`: the KU's deck, rendered. `upload(name, path)` sends one of FILES to the server. Returns the
    result the server stores: {video, items, flags, cost_usd}."""
    manifest = manifest or RunManifest(run_id=f"video-{payload['ku']['id']}-{payload['level']}")
    critic_model = critic_model or model
    ku = UploadKU.model_validate(payload["ku"])
    level, prereqs = int(payload["level"]), payload.get("prereqs", [])
    emphasis = payload.get("emphasis") or "balanced"
    tone = payload.get("tone") or "casual"
    variant = ("" if emphasis == "balanced" else f"-{emphasis}") + ("" if tone == "casual" else f"-{tone}")
    ku_dir = Path(work_dir) / (dir_name or f"{ku.id}-L{level}{variant}")
    ku_dir.mkdir(parents=True, exist_ok=True)

    corpus = CourseCorpus(course_name=payload["course_name"], syllabus_path="", syllabus_text=payload.get("syllabus_text", ""), decks=[deck])
    if make_video is None:
        from animation_agent.renderer import missing_latex_tools

        if missing := missing_latex_tools():
            raise RuntimeError(f"LaTeX is missing on this machine ({', '.join(missing)}), so formulas can't render")
        make_video = pipeline_make_video()
    by_n = {s.slide_number: s for s in deck.slides}

    def write_gen(script_path: Path) -> tuple:
        """The questions, frame and claims. They need only the script (its checkpoint segment and the slides it cites),
        not the voices or the render, so they are written beside them."""
        script = json.loads(Path(script_path).read_text())
        slides = [by_n[n] for n in source_slide_numbers(script) if n in by_n]
        log(f"video {ku.id}: writing its questions and claims")
        text, images = slides_material(slides)
        return generate_video_gen(
            ku, script, {"checkpoint_times": checkpoint_position(script)}, (with_correction(ku, text), images),
            model=model, critic_model=critic_model, manifest=manifest, log=log, level=level,
        )

    def write_terms(script_path: Path) -> list:
        """The glossary of the terms the lines say (assessment_agent/glossary.py). It needs only the script, so it is
        written beside the voices and the render; placing the terms waits for the voices' word timings."""
        script = json.loads(Path(script_path).read_text())
        slides = [by_n[n] for n in source_slide_numbers(script) if n in by_n]
        return write_glossary(ku, script, slides_material(slides)[0], model=model, manifest=manifest)

    pool = ThreadPoolExecutor(max_workers=2)
    early: list[Future] = []
    early_terms: list[Future] = []

    def on_script(path: Path) -> None:
        early.append(pool.submit(write_gen, path))
        early_terms.append(pool.submit(write_terms, path))

    log(f"video {ku.id} at level {level}" + "".join(f", {x}" for x in (emphasis, tone) if x not in ("balanced", "casual"))
        + ": making it")
    try:
        # skip_critic: the storyboard's critique changes nothing in the video (it is only recorded), and here its record
        # would land in a work folder the worker deletes, so it was about a seventh of each video's cost for nothing.
        # The benchmarks (scripts/visual_benchmark.py) judge videos with their own judge.
        final = make_video(
            ku, corpus, ku_dir, manifest=manifest, level=level, prereq_titles=[p["title"] for p in prereqs], style="dialogue",
            visuals="templates", skip_critic=True, on_script=on_script, emphasis=emphasis,
            # SYLLABYTE_TTS=elevenlabs: the characters' voices from ElevenLabs (cast.json elevenlabs_voice); Kokoro else
            **({"tts": "elevenlabs"} if os.environ.get("SYLLABYTE_TTS", "").strip().lower() == "elevenlabs" else {}),
            **({"tone": tone} if tone != "casual" else {}),
            **({"focus": focus} if focus else {}),
        )
        if final is None:
            raise RuntimeError(f"{ku.id}: a segment fell back to the caption template, so the video was not assembled")
        manifest_ui = build_ui_manifest(ku_dir)
        script = json.loads((ku_dir / "script.json").read_text())
        # a pipeline that did not call on_script (or reused nothing) writes them now, as before
        gen, flags = early[0].result() if early else write_gen(ku_dir / "script.json")
        terms = video_terms(lambda: early_terms[0].result() if early_terms else write_terms(ku_dir / "script.json"),
                            ku_dir, {s.slide_number for s in deck.slides}, log=log)
    finally:
        pool.shutdown(wait=True)

    refs = [SlideRef(deck_name=deck.name, slide_number=n) for n in manifest_ui["source_slides"]]
    items = video_items(ku.id, payload["topic_id"], gen, refs)
    balance_positions(items, position_offset(ku.id))
    first = (prereqs[0]["id"], prereqs[0]["short_title"]) if prereqs else None
    record = video_record(
        ku=ku, short_title=payload["short_title"], topic_id=payload["topic_id"], lecture_n=int(payload["lecture_n"]), level=level,
        manifest_ui=manifest_ui, g=gen, claims=video_claims(gen, script), prereq_short_titles=[p["short_title"] for p in prereqs],
        first_prereq=first, terms=terms,
    )
    for name, relative in FILES.items():
        upload(name, ku_dir / relative)
    return {
        "video": record,
        "items": [i.model_dump(mode="json") for i in items],
        "flags": flags,
        "cost_usd": round(manifest.total_cost_usd(PRICE_PER_MTOK, CACHE_READ_SHARE), 4),
    }


def run_misconception_job(
    payload: dict, deck: SlideDeck, work_dir: str | Path, upload: Callable[[str, Path], None], **kw,
) -> dict:
    """A misconception clip (plan/engagement-feedback-implementation-plan.md, "Misconception clips"): the KU's video at
    the student's level, built around one wrong answer given with certainty. payload: a video job's, plus clip_key
    ("item_id|choice") and misconception (stem, options, correct_index, chosen, explanation). Its questions get ids of
    their own, so they never clash with the KU's video's; its checkpoint question is the follow-up the app asks."""
    from script_generation_agent.misconception import misconception_focus

    key = str(payload["clip_key"])
    tag = "mc-" + "".join(c if c.isalnum() else "-" for c in key)
    result = run_video_job(payload, deck, work_dir, upload, focus=misconception_focus(payload["misconception"]), dir_name=tag, **kw)
    renamed = {i["id"]: f"{tag}-{i['id']}" for i in result["items"]}
    for item in result["items"]:
        item["id"] = renamed[item["id"]]
    video = result["video"]
    video["checkpoint"]["item_id"] = renamed.get(video["checkpoint"]["item_id"], video["checkpoint"]["item_id"])
    for field in ("next_session_item_id", "prove_it_item_id"):
        video[field] = renamed.get(video[field], video[field])
    result["flags"] = [{**f, "id": renamed.get(f.get("id"), f.get("id"))} for f in result.get("flags", [])]
    return result
