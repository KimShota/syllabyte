#!/usr/bin/env python
"""
End-to-end Week-1 orchestrator: syllabus + slides -> short-form videos.

    uv run python scripts/generate_shorts.py \\
        --syllabus data/courses/cs101/syllabus.pdf \\
        --slides data/courses/cs101/slides/*.pdf \\
        --n-videos 3 --quality low --out runs/dev

Every stage's output is written to runs/<run_id>/ as JSON (or media files)
per syllabyte_common.run_store.RunDir, so a re-run with --from-stage picks
up from any stage instead of recomputing everything. Stage order:

    ingest -> extract_kus -> script -> tts -> animate -> assemble

Within a KU, a stage is skipped automatically if its output already exists
on disk UNLESS --from-stage explicitly names that stage or an earlier one
(which forces recomputation of everything from that point on). The animate
stage also checkpoints each segment (render/seg_i/render_result.json), so
a run that dies partway resumes from the first unfinished segment.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

# Make the sibling `packages/*/…` dirs importable when run via `uv run
# python scripts/generate_shorts.py` without a full `uv sync` editable
# install path issue — harmless no-op once the packages are installed.
sys.path.insert(0, str(Path(__file__).parent.parent))

from ingestion_agent.corpus import build_corpus
from curriculum_alignment_agent.ku_extractor import extract_kus, select_kus
from script_generation_agent.critic import critique_storyboard, write_script_with_critique
from script_generation_agent.storyboard import write_storyboard
from animation_agent.tts import build_srt, concat_wavs, synthesize_segments
from animation_agent.renderer import missing_latex_tools, render_segment
from animation_agent.assemble import assemble_ku_video
from animation_agent.dialogue_band import compose_dialogue_video
from syllabyte_common.models import (
    CourseCorpus,
    CritiqueResult,
    DialogueScript,
    KnowledgeUnit,
    KUList,
    RenderResult,
    RenderResultList,
    RenderSegment,
    RunManifest,
    Script,
    Segment,
    SegmentAudioList,
    load_script,
)
from syllabyte_common.run_store import RunDir, new_run_id

STAGES = ["ingest", "extract_kus", "script", "tts", "animate", "assemble"]


def stage_index(name: str) -> int:
    return STAGES.index(name)


def log(msg: str) -> None:
    print(f"[generate_shorts] {msg}", flush=True)


SEGMENT_RESULT_FILE = "render_result.json"


def segment_render_key(segment: Segment, beat_durations: list[float], quality: str) -> str:
    """Identifies a segment render's inputs, so a checkpoint is only reused
    for the same beats, timings and quality."""
    payload = segment.model_dump_json() + json.dumps(beat_durations) + quality
    return hashlib.sha256(payload.encode()).hexdigest()


def load_segment_result(seg_dir: Path, key: str) -> RenderResult | None:
    path = seg_dir / SEGMENT_RESULT_FILE
    if not path.exists():
        return None
    saved = json.loads(path.read_text())
    result = RenderResult.model_validate(saved["result"])
    if saved.get("key") != key or result.video_path is None or not Path(result.video_path).exists():
        return None
    return result


def save_segment_result(seg_dir: Path, key: str, result: RenderResult) -> None:
    (seg_dir / SEGMENT_RESULT_FILE).write_text(
        json.dumps({"key": key, "result": result.model_dump()}, indent=2)
    )


def render_segment_for(script, i: int, frame: str) -> RenderSegment:
    """Segment i as the animation stage sees it: with the colour key, the frame, and, for a segment drawn from
    templates, the calls of the segments before it (replayed first, so the picture carries over)."""
    from animation_agent.visuals.calls import carried_calls

    seg = script.segments[i]
    templates = getattr(seg, "drawn_by", "code") == "templates"
    return RenderSegment(**seg.model_dump(exclude={"drawn"}), colour_key=script.colour_key, frame=frame,
                         templates=templates, carried=carried_calls(script, i) if templates else [])


def voice_key(script) -> str:
    """What a script's voices depend on: each line's words and speaker (not its pictures)."""
    return json.dumps([[(b.narration, getattr(b, "speaker", None)) for b in seg.beats] for seg in script.segments])


class EarlyVoices:
    """Synthesizes a script's narration in the background as soon as its lines pass the writer's checks, while
    the template calls are written and the critic reads it (TTS is local and needs only the words). take() hands
    the result over if the final script still has those words, moving the WAVs into the audio dir; a rewritten
    script is synthesized again as before. One job at a time (each backend uses one voice model)."""

    def __init__(self, audio_dir: Path, backend: str):
        self.audio_dir, self.backend = audio_dir, backend
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.jobs: dict[str, tuple[Path, object]] = {}
        self.segments: dict[str, list[Future]] = {}  # each job's segments, as each one is spoken

    def start(self, script) -> None:
        key = voice_key(script)
        if key in self.jobs:
            return
        out = self.audio_dir / f"early-{hashlib.sha256(key.encode()).hexdigest()[:12]}"
        log("    voices: starting the narration now that the lines passed")
        done = [Future() for _ in script.segments]
        self.segments[key] = done

        def finished(i, audio, done=done):
            done[i].set_result(audio)

        job = self.pool.submit(synthesize_segments, script, out, self.backend, finished)

        def failed(f, done=done):  # a failed job fails the segments it never reached
            if f.exception() is not None:
                for d in done:
                    if not d.done():
                        d.set_exception(f.exception())

        job.add_done_callback(failed)
        self.jobs[key] = (out, job)

    def stream(self, script) -> list[Future] | None:
        """Each segment's audio as it is spoken (beat durations only: take() moves the files), or None when the
        voices were started on other lines."""
        return self.segments.get(voice_key(script)) if voice_key(script) in self.jobs else None

    def take(self, script) -> list | None:
        import shutil

        job = self.jobs.get(voice_key(script))
        if job is None:
            # The lines were rewritten after the voices started: let that job finish (it started a whole
            # rewrite ago, so it is long done) so it never shares the voice model with the synthesis that follows.
            self.pool.shutdown(wait=True, cancel_futures=True)
            return None
        out, future = job
        try:
            audios = future.result()
        except Exception as e:  # fall back to synthesizing here
            log(f"    voices: early synthesis failed ({e}); synthesizing again")
            return None
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        moved = []
        for a in audios:
            target = self.audio_dir / Path(a.wav_path).name
            shutil.move(a.wav_path, target)
            moved.append(a.model_copy(update={"wav_path": str(target)}))
        shutil.rmtree(out, ignore_errors=True)
        return moved

    def close(self) -> None:
        import shutil

        # Don't wait for a job whose script was rewritten: it cleans up after itself when it finishes.
        self.pool.shutdown(wait=False, cancel_futures=True)
        for out, future in self.jobs.values():
            future.add_done_callback(lambda _, out=out: shutil.rmtree(out, ignore_errors=True))
        self.jobs.clear()


def make_ku_video(
    ku: KnowledgeUnit,
    corpus: CourseCorpus,
    ku_dir: Path,
    *,
    manifest: RunManifest,
    save_manifest=lambda: None,
    level: int | None = None,
    prereq_titles: list[str] | None = None,
    tts: str = "kokoro",
    quality: str = "low",
    parallel_segments: int = 5,
    skip_critic: bool = False,
    allow_fallback: bool = False,
    force_from: int = len(STAGES),
    style: str = "monologue",
    visuals: str = "codegen",
    on_script=None,
    focus: str | None = None,
    emphasis: str = "balanced",
    tone: str = "casual",
) -> Path | None:
    """One KU's video: script (at `level` when given) -> tts -> animate ->
    assemble, under `ku_dir`, reusing whatever each stage already wrote there
    unless `force_from` names that stage or an earlier one. Returns the
    final.mp4, or None when a segment fell back to the caption template and
    `allow_fallback` is off. `save_manifest` is called after each stage that
    spent tokens. With style="dialogue" (needs `level`) two characters talk
    the idea through: Manim draws the top 70% and the band with the speaking
    character and captions goes underneath (dialogue_band.py). `on_script(script_path)` is called once script.json
    exists, before the voices and the render. `focus` (storyboard visuals only) is extra direction for the script,
    such as the misconception a clip must address (script_generation_agent/misconception.py). `emphasis` (storyboard
    visuals only): what the viewer asked the video to stress, intuition, balanced or formal detail
    (script_generation_agent/sequence.py with_emphasis). `tone` (storyboard visuals only): how the characters talk,
    casual (the Gen-Z dialogue) or academic (sequence.py with_tone; plan/dialogue-tone-plan.md)."""
    # Stage 3: script + critique
    critic_future = None
    script_path = ku_dir / "script.json"
    critique_path = ku_dir / "critique.json"
    audio_dir = ku_dir / "audio"
    audio_manifest_path = audio_dir / "segment_audio.json"
    early_voices = EarlyVoices(audio_dir, tts)
    if style == "dialogue" and (force_from <= stage_index("tts") or not audio_manifest_path.exists()):
        # the voice model and the cast's voices load while the storyboard is planned, not after its lines
        from animation_agent.tts import start_warming
        from syllabyte_common.cast import load_cast

        cast = load_cast()
        start_warming([cast.explainer.voice, cast.peer.voice], tts)
    if force_from <= stage_index("script") or not script_path.exists():
        log(f"[3/6] script: writing + critiquing script for {ku.id}")
        try:
            if visuals == "templates":
                # A storyboard: lines and pictures from one call. Its critique runs beside the voices and the
                # render, so the video never waits for it (nothing is rewritten from it; it is recorded).
                script = write_storyboard(ku, corpus, level=level or 2, prereq_titles=prereq_titles,
                                          manifest=manifest, on_lines_ready=early_voices.start, focus=focus,
                                          emphasis=emphasis, tone=tone)
                if not skip_critic:
                    critic_job = ThreadPoolExecutor(max_workers=1)
                    critic_future = critic_job.submit(critique_storyboard, script, corpus, ku, level=level or 2,
                                                      manifest=manifest, emphasis=emphasis, tone=tone)
                    critic_job.shutdown(wait=False)
                critique_result = CritiqueResult(ku_id=ku.id, passed=True)
            else:
                script, critique_result = write_script_with_critique(
                    ku, corpus, manifest=manifest, skip_critic=skip_critic,
                    level=level, prereq_titles=prereq_titles, style=style, visuals=visuals,
                    on_lines_ready=early_voices.start,
                )
        except BaseException:
            early_voices.close()
            raise
        script_path.write_text(script.model_dump_json(indent=2))
        critique_path.write_text(critique_result.model_dump_json(indent=2))
        save_manifest()
    else:
        log(f"[3/6] script: reusing existing script for {ku.id}")
        script = load_script(script_path.read_text())
    if on_script is not None:
        on_script(script_path)  # lets the caller start work that needs only the script, beside the voices and render

    # Stage 4: TTS (it starts as soon as the lines pass, beside the line check; each segment renders as soon as
    # its own voice is done, while the rest are spoken)
    def save_audio(segment_audios) -> None:
        audio_dir.mkdir(parents=True, exist_ok=True)
        audio_manifest_path.write_text(
            SegmentAudioList(items=segment_audios).model_dump_json(indent=2)
        )
        concat_wavs(segment_audios, audio_dir / "narration.wav")
        build_srt(script, segment_audios, audio_dir / "captions.srt")

    audio_stream = None
    if force_from <= stage_index("tts") or not audio_manifest_path.exists():
        audio_stream = early_voices.stream(script)
        if audio_stream is not None:
            log(f"[4/6] tts: the narration is being spoken; each segment renders when its voice is done ({tts})")
            segment_audios = None
        else:
            early_voices.take(script)  # lets a job on other lines finish before the voice model is used again
            log(f"[4/6] tts: synthesizing narration ({tts})")
            segment_audios = synthesize_segments(script, audio_dir, backend_name=tts)
            save_audio(segment_audios)
    else:
        log(f"[4/6] tts: reusing existing audio for {ku.id}")
        segment_audios = SegmentAudioList.model_validate_json(
            audio_manifest_path.read_text()
        ).items

    respoken: list = []
    respeak_lock = threading.Lock()

    def audio_of(i: int):
        if audio_stream is None:
            return segment_audios[i]
        try:
            return audio_stream[i].result()
        except Exception as e:  # the early voices failed: speak the script here, once, as before
            with respeak_lock:
                if not respoken:
                    log(f"    voices: early synthesis failed ({e}); synthesizing again")
                    respoken.extend(synthesize_segments(script, audio_dir, backend_name=tts))
            return respoken[i]

    def finish_audio():
        nonlocal segment_audios
        if segment_audios is None and respoken:
            segment_audios = list(respoken)
            save_audio(segment_audios)
        if segment_audios is None:
            segment_audios = early_voices.take(script)
            if segment_audios is None:  # the early voices failed: speak it here
                segment_audios = synthesize_segments(script, audio_dir, backend_name=tts)
            save_audio(segment_audios)
        early_voices.close()
        return segment_audios

    # Stage 5: animate
    render_dir = ku_dir / "render"
    render_results_path = render_dir / "render_results.json"
    if force_from <= stage_index("animate") or not render_results_path.exists():
        log(f"[5/6] animate: rendering {len(script.segments)} segment(s), quality={quality}")
        if missing := missing_latex_tools():
            raise SystemExit(
                f"LaTeX is missing ({', '.join(missing)} not on PATH), so formulas can't render. "
                "Install it as in README.md step 2 (brew install --cask basictex, then the tlmgr "
                "packages) and open a new shell."
            )
        forced = force_from <= stage_index("animate")
        frame = "dialogue" if isinstance(script, DialogueScript) else "full"

        def animate_segment(i: int, seg: Segment, audio) -> RenderResult:
            seg_dir = render_dir / f"seg_{i}"
            key = segment_render_key(seg, audio.beat_durations, quality)
            if not forced and (done := load_segment_result(seg_dir, key)) is not None:
                log(f"    segment {i}: reusing finished render (tier={done.tier})")
                return done
            t0 = time.monotonic()
            result = render_segment(
                seg, i, audio.beat_durations, seg_dir,
                quality=quality, manifest=manifest,
            )
            save_segment_result(seg_dir, key, result)
            log(
                f"    segment {i}: tier={result.tier} attempts={result.attempts} "
                f"({time.monotonic() - t0:.1f}s)"
            )
            return result

        # Segments are independent (own seg_i dir and Seg{i} class) and
        # spend their time waiting on the API or a manim subprocess, so
        # threads run them concurrently. Results keep segment order.
        with ThreadPoolExecutor(max_workers=parallel_segments) as pool:
            futures = [
                pool.submit(lambda i=i: animate_segment(i, render_segment_for(script, i, frame), audio_of(i)))
                for i in range(len(script.segments))
            ]
            render_results = [f.result() for f in futures]
        segment_audios = finish_audio()
        render_dir.mkdir(parents=True, exist_ok=True)
        render_results_path.write_text(
            RenderResultList(items=render_results).model_dump_json(indent=2)
        )
        save_manifest()
    else:
        log(f"[5/6] animate: reusing existing renders for {ku.id}")
        render_results = RenderResultList.model_validate_json(
            render_results_path.read_text()
        ).items
        segment_audios = finish_audio()

    # Fallback segments show narration captions instead of a real visual;
    # don't ship a video containing one unless explicitly allowed.
    fallback = [r.segment_index for r in render_results if r.tier == "template_fallback"]
    if fallback and not allow_fallback:
        log(
            f"    !! {ku.id}: segment(s) {fallback} fell back to the caption template "
            "(no real visual). Not assembling. Re-run with --from-stage animate to "
            "retry, or pass --allow-fallback to ship it anyway."
        )
        return None
    if fallback:
        log(f"    !! {ku.id}: shipping with caption-fallback segment(s) {fallback} (--allow-fallback)")

    # Stage 6: assemble
    final_path = ku_dir / "final.mp4"
    if force_from <= stage_index("assemble") or not final_path.exists():
        log(f"[6/6] assemble: syncing + concatenating")
        diagnostics = assemble_ku_video(
            ku_dir, render_results, segment_audios,
            audio_dir / "narration.wav",
        )
        if isinstance(script, DialogueScript):
            # final.mp4 is the animation alone so far: add the character-and-caption band under it.
            animation = ku_dir / "animation.mp4"
            final_path.replace(animation)
            compose_dialogue_video(animation, final_path, script, segment_audios, quality, work_dir=ku_dir / "render")
            log("    + dialogue band (speaker and captions) under the animation")
        (ku_dir / "assembly_diagnostics.json").write_text(json.dumps(diagnostics, indent=2))
        log(f"    -> {diagnostics['final_path']} (max drift {diagnostics['max_abs_drift_seconds']:.2f}s)")
    else:
        log(f"[6/6] assemble: {ku.id} already has final.mp4")
    if critic_future is not None:
        # the critique is only recorded (nothing is rewritten from it), so the video doesn't wait for it
        def recorded(f, critique_path=critique_path):
            _record_critique(f, critique_path)
            save_manifest()

        if critic_future.done():
            recorded(critic_future)
        else:
            log("    critique: still being written; it is recorded when done (the video is ready)")
            critic_future.add_done_callback(recorded)
    return final_path


def _record_critique(future, critique_path: Path) -> None:
    """Writes the storyboard's critique once it is in (it ran beside the voices and the render)."""
    try:
        result = future.result()
    except Exception as e:  # the video is made either way; a missing critique is reported, not fatal
        log(f"    critique failed: {e}")
        return
    critique_path.write_text(result.model_dump_json(indent=2))
    r = result.rounds[0]
    log(f"    critique: coherence={r.pedagogical_coherence} accuracy={r.conceptual_accuracy} "
        f"appropriateness={r.learner_appropriateness} visual_alignment={r.visual_alignment} passed={result.passed}")


def run(args: argparse.Namespace) -> None:
    run_dir = RunDir(args.out)
    force_from = stage_index(args.from_stage) if args.from_stage else len(STAGES)

    manifest_path = "manifest.json"
    manifest = (
        run_dir.load_json(manifest_path, RunManifest)
        if run_dir.exists(manifest_path) and force_from > stage_index("ingest")
        else RunManifest(run_id=new_run_id())
    )

    # -- Stage 1: ingest -----------------------------------------------------
    if force_from <= stage_index("ingest") or not run_dir.exists("corpus.json"):
        log(f"[1/6] ingest: {args.syllabus} + {len(args.slides)} deck(s)")
        corpus = build_corpus(args.syllabus, args.slides, run_dir.root / "images")
        run_dir.save_json("corpus.json", corpus)
    else:
        log("[1/6] ingest: reusing existing corpus.json")
        corpus = run_dir.load_json("corpus.json", CourseCorpus)
    manifest.course_name = corpus.course_name
    run_dir.save_json(manifest_path, manifest)

    # -- Stage 2: extract_kus -------------------------------------------------
    if force_from <= stage_index("extract_kus") or not run_dir.exists("kus.json"):
        log("[2/6] extract_kus: calling Claude per deck")
        kus = extract_kus(corpus, manifest=manifest)
        run_dir.save_json("kus.json", kus)
        run_dir.save_json(manifest_path, manifest)
    else:
        log("[2/6] extract_kus: reusing existing kus.json")
        kus = run_dir.load_json("kus.json", KUList)

    if args.ku_ids:
        by_id = {ku.id: ku for ku in kus.knowledge_units}
        missing = [kid for kid in args.ku_ids if kid not in by_id]
        if missing:
            raise SystemExit(f"--ku-ids not found in kus.json: {missing}")
        selected: list[KnowledgeUnit] = [by_id[kid] for kid in args.ku_ids]
    else:
        selected = select_kus(kus, args.n_videos)

    log(f"Selected {len(selected)} KU(s): {[k.id for k in selected]}")
    run_dir.path("selected_kus.json").write_text(
        json.dumps([k.id for k in selected], indent=2)
    )

    # -- Per-KU stages: script -> tts -> animate -> assemble ------------------
    failed_kus: list[str] = []
    for ku in selected:
        log(f"--- KU: {ku.id} ({ku.title}) ---")
        if make_ku_video(
            ku, corpus, run_dir.ku_dir(ku.id), manifest=manifest,
            save_manifest=lambda: run_dir.save_json(manifest_path, manifest),
            tts=args.tts, quality=args.quality, parallel_segments=args.parallel_segments,
            skip_critic=args.skip_critic, allow_fallback=args.allow_fallback, force_from=force_from,
            level=args.level, style=args.style, visuals=args.visuals,
        ) is None:
            failed_kus.append(ku.id)

    if failed_kus:
        log(f"FAILED (no final.mp4 for): {failed_kus}. Run directory: {run_dir.root}")
        raise SystemExit(1)
    log(f"Done. Run directory: {run_dir.root}")
    log(f"Next: uv run python scripts/report.py --run {run_dir.root}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--syllabus", required=True, help="Path to the course syllabus (.pdf or .docx)")
    parser.add_argument("--slides", nargs="+", required=True, help="Path(s) to slide deck(s) (.pdf or .pptx)")
    parser.add_argument("--n-videos", type=int, default=3, help="How many top-ranked KUs to produce videos for")
    parser.add_argument("--ku-ids", nargs="+", default=None, help="Override selection with explicit KU ids")
    parser.add_argument("--out", default="runs/dev", help="Run output directory")
    parser.add_argument("--tts", default="kokoro", choices=["kokoro", "say", "elevenlabs"])
    parser.add_argument("--quality", default="low", choices=["low", "high"])
    parser.add_argument("--level", type=int, choices=[1, 2, 3], default=None, help="write each script for this level")
    parser.add_argument(
        "--style", default="monologue", choices=["monologue", "dialogue"],
        help="dialogue: two characters talk the idea through (needs --level and media/characters/cast.json)",
    )
    parser.add_argument(
        "--visuals", default="codegen", choices=["codegen", "templates"],
        help="templates: draw lines with the visual template library (dialogue only)",
    )
    parser.add_argument("--from-stage", default=None, choices=STAGES, help="Force recomputation from this stage onward")
    parser.add_argument("--skip-critic", action="store_true", help="Skip the semantic critique round (faster iteration)")
    parser.add_argument(
        "--parallel-segments", type=int, default=3,
        help="Segments rendered at once per KU (1 = one after another)",
    )
    parser.add_argument(
        "--allow-fallback", action="store_true",
        help="Assemble videos even if a segment fell back to the caption template",
    )
    return parser.parse_args()


if __name__ == "__main__":
    run(parse_args())
