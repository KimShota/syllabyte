"""
Shared Pydantic schemas used across every stage of the Week-1 pipeline:

    ingest -> extract_kus -> write_script (+critique) -> tts -> animate -> assemble

Every stage reads/writes these types to/from JSON under runs/<run_id>/, so the
CLI can resume from any stage (see run_store.py).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

# --------------------------------------------------------------------------
# Stage 1 — Ingestion (syllabus + slide decks -> CourseCorpus)
# --------------------------------------------------------------------------


class Slide(BaseModel):
    deck_name: str
    slide_number: int  # 1-indexed
    text: str
    notes: str = ""
    image_path: str | None = None  # PNG rendered from the slide, if available


class SlideDeck(BaseModel):
    name: str
    source_path: str
    slides: list[Slide] = Field(default_factory=list)
    has_images: bool = False  # False when parsed from a PPTX with no LibreOffice available


class CourseCorpus(BaseModel):
    course_name: str
    syllabus_path: str
    syllabus_text: str
    decks: list[SlideDeck] = Field(default_factory=list)

    def slide_by_ref(self, deck_name: str, slide_number: int) -> Slide | None:
        for deck in self.decks:
            if deck.name == deck_name:
                for slide in deck.slides:
                    if slide.slide_number == slide_number:
                        return slide
                # a handout prints several slides on a page, and the KU cites the number printed on the slide
                # (runs/p5: slide 25 of a 5-page deck): the page that prints that number on a line of its own
                for slide in deck.slides:
                    if any(line.strip() == str(slide_number) for line in slide.text.splitlines()):
                        return slide
        return None


# --------------------------------------------------------------------------
# Stage 2 — Curriculum Alignment (Knowledge Unit extraction)
# --------------------------------------------------------------------------

BloomLevel = Literal[
    "remember", "understand", "apply", "analyze", "evaluate", "create"
]


class SlideRef(BaseModel):
    deck_name: str
    slide_number: int


class Exclusion(BaseModel):
    """Something a unit leaves out because another unit teaches it."""

    what: str  # e.g. "the MGF proof"
    unit: str  # the id of the unit that teaches it


class KnowledgeUnit(BaseModel):
    id: str  # short slug, e.g. "ku-gradient-descent"
    title: str
    summary: str
    bloom_level: BloomLevel
    cognitive_load: Literal["low", "medium", "high"]
    prerequisites: list[str] = Field(default_factory=list)  # other KU ids
    source_refs: list[SlideRef] = Field(default_factory=list)
    visual_idea: str  # 1-sentence idea for how this KU could be visualized
    short_worthiness: int = Field(ge=1, le=5)
    short_worthiness_reason: str
    # what the slides state on this that is false (a slip, a missing condition) and what holds instead; "" when nothing
    correction: str = ""
    # What the video's instructional sequence is chosen from (plan/instructional-sequences-plan.md;
    # script_generation_agent/sequence.py). None: not known (a KU extracted before these existed).
    # concept: a definition, theorem or relationship (why it holds); procedure: an algorithm or method (how to run it)
    kind: Literal["concept", "procedure"] | None = None
    # a wrong idea students of this course really have about it, and what holds instead; "" when it has none worth
    # staging (then no video stages one)
    misconception: str | None = None
    # another method or idea it is naturally compared with (e.g. "linear search"); "" when none
    alternative: str | None = None
    # The unit as a learning objective (plan/lecture-objectives-plan.md L1). Empty on KUs made before the lecture plan
    # step; then every brief is what it was.
    # one sentence, "After this video you can ...", one main verb (state, explain why, prove, compute, choose, trace)
    objective: str = ""
    # concept: what it is and why it holds; application: use it on a problem; reasoning: a proof, comparing methods,
    # finding the error. None: not known.
    unit_type: Literal["concept", "application", "reasoning"] | None = None
    # the ideas, results and examples this unit's video teaches (short phrases)
    covers: list[str] = Field(default_factory=list)
    # ids of units it may recall in one line, not teach (prerequisites, or a folded lemma's statement)
    supporting: list[str] = Field(default_factory=list)
    # what it leaves out because another unit teaches it
    excludes: list[Exclusion] = Field(default_factory=list)


def with_correction(ku: KnowledgeUnit, material: str) -> str:
    """The slides' text with the unit's correction after it, so every call that reads the slides (the writers and
    their critics) follows it. The slides' images still show the slip."""
    if not ku.correction.strip():
        return material
    return (f"{material}\n\n[correction]\nThe slides have a slip on this idea. Follow this instead of what they say or "
            f"draw, and never teach, test or mention the slip itself: {ku.correction.strip()}")


def unit_name(ku_id: str) -> str:
    """A unit's id read as words, for a brief that has only the id ("ku-zero-variance" -> "zero variance")."""
    return ku_id.removeprefix("ku-").replace("-", " ").strip() or ku_id


def has_scope(ku: KnowledgeUnit) -> bool:
    """Whether the unit was planned as a learning objective (plan/lecture-objectives-plan.md); a unit made before has
    none of these fields, and every brief is then what it was."""
    return bool(ku.objective.strip() or ku.covers or ku.supporting or ku.excludes)


# What "reached" means for a video, by unit type (plan/lecture-objectives-plan.md step 5: on Probability Ch9, 10 of 11
# videos stopped short: a proof step asserted, an example's number never computed, a definition shown only by one
# case, the answer to the viewer's pause given as a formula).
_REACH = {
    "reasoning": [
        "state the result with its conditions (hypotheses) once, in the course's notation;",
        "show every step of the argument the slides give, each on its own snapshot with its reason: a step the "
        "objective needs is never only asserted (\"the variance of the mean is sigma squared over n\" needs its "
        "why: independence, and the 1/n squared);",
        "end the argument on its conclusion, said in words (\"so the sample mean converges to mu in probability\").",
    ],
    "application": [
        "state the method or formula in general once (\"P of X equals k is e to the minus lambda, lambda to the k, "
        "over k factorial\"), then use it;",
        "carry the worked example to its final answer: the number is computed and said aloud, and the condition the "
        "method needs is checked;",
    ],
    "concept": [
        "state the definition or result precisely once, in general and with its conditions (\"for every epsilon "
        "greater than zero\"), not only through one example;",
    ],
}
_REACH_ALL = [
    "the line that answers the viewer's pause gives the result itself (the number, or the conclusion), not only how "
    "to get it;",
    "the end restates the objective's result, so the viewer leaves with it.",
]


def scope_lines(ku: KnowledgeUnit, use: Literal["video", "questions", "critic"]) -> str:
    """The unit's objective, what it covers, recalls and leaves to other units, worded for the brief that reads it
    (plan/lecture-objectives-plan.md L5). "" for a unit without them."""
    if not has_scope(ku):
        return ""
    objective = ku.objective.strip()
    covers = "; ".join(c.strip() for c in ku.covers if c.strip())
    supporting = "; ".join(unit_name(s) for s in ku.supporting)
    excludes = "; ".join(e.what.strip() for e in ku.excludes if e.what.strip())
    if use == "video":
        out = []
        if objective:
            out.append(f"  objective (this video's one goal: the initiate segment states it, worded for this viewer's "
                       f"level, and the video reaches it by the end): {objective}")
        if covers:
            out.append(f"  covers (what this video teaches; where it lists several examples, ONE worked example is "
                       f"enough, the rest at most named): {covers}")
        if supporting:
            out.append(f"  supporting (recall each in one line at most: name it and use its result; never re-derive "
                       f"or re-explain it, and never ask the viewer about it): {supporting}")
        if excludes:
            out.append(f"  excludes (other videos of this lecture teach these: leave them out, with at most one line "
                       f"pointing to them, e.g. \"that proof is its own video\"): {excludes}")
        out.append("  reaching the objective (these come before \"key steps only\"; a viewer must be able to do the "
                   "objective from what the video shows):")
        out += [f"    - {rule}" for rule in _REACH.get(ku.unit_type or "", [])] + [f"    - {rule}" for rule in _REACH_ALL]
        return "\n".join(out) + "\n"
    if use == "questions":
        out = []
        if objective:
            out.append(f"Objective of this unit's video: {objective}")
        if covers:
            out.append(f"It covers: {covers}")
        if excludes:
            out.append(f"Other units teach and test these, so no question here may need them: {excludes}")
        out.append("Every question tests this unit's objective and what it covers, not a neighbouring unit's.")
        return "\n".join(out) + "\n"
    out = ["Scope. This video is one of a lecture's videos and has one objective."]
    if objective:
        out.append(f"Its objective: {objective}")
    if covers:
        out.append(f"It should teach: {covers} (one worked example is enough: an example listed but not worked is "
                   f"not a fault)")
    if supporting:
        out.append(f"It may recall in one line, not teach: {supporting}")
    if excludes:
        out.append(f"It must leave out (other videos teach them): {excludes}")
    out.append('Add an issue starting "scope:" for each of these: a step it must leave out; an idea it may only recall, '
               "taught at length; the objective not reached by the end.")
    return "\n".join(out) + "\n"


class KUList(BaseModel):
    knowledge_units: list[KnowledgeUnit]


# --------------------------------------------------------------------------
# Stage 3 — Script Generation
# --------------------------------------------------------------------------

Phase = Literal["prepare", "initiate", "deliver", "end"]


class Beat(BaseModel):
    """One spoken sentence paired with the one visual action shown while it
    is spoken — Code2Video's lecture_lines[i] <-> animations[i] pairing
    (github.com/showlab/Code2Video). Each beat is synthesized to its own
    audio clip (tts.py), and the scene pads each beat's animations to that
    clip's exact end time (layout.GridLayoutScene.end_beat), so visual N is
    on screen while sentence N is being said."""
    narration: str
    visual: str


class Segment(BaseModel):
    phase: Phase
    beats: list[Beat] = Field(min_length=1)
    source_refs: list[SlideRef] = Field(default_factory=list, min_length=1)

    @model_validator(mode="before")
    @classmethod
    def _upgrade_legacy(cls, data: Any) -> Any:
        """Loads pre-beat script.json files (one `narration` paragraph + a
        `visual.animation_steps` list with no per-sentence pairing) as a
        single beat, so old runs still load in report.py."""
        if isinstance(data, dict) and "beats" not in data and "narration" in data:
            data = dict(data)
            steps = (data.pop("visual", None) or {}).get("animation_steps", [])
            data["beats"] = [{"narration": data.pop("narration"), "visual": "; ".join(steps)}]
        return data

    @property
    def narration(self) -> str:
        return " ".join(beat.narration for beat in self.beats)


# Manim colour constants that read well on the black background (no dark _D/_E shades). WHITE stays for neutral text.
KeyColour = Literal["BLUE", "GREEN", "YELLOW", "ORANGE", "RED", "PURPLE", "TEAL", "PINK", "GOLD"]


class TermColour(BaseModel):
    """One thing the video shows repeatedly (a group, a quantity) and the one colour it has in every segment."""

    term: str
    colour: KeyColour


class Script(BaseModel):
    ku_id: str
    title: str
    segments: list[Segment]
    # The video's colour key: every segment's animation is written separately, so without it the same thing can change
    # colour between segments (plan/per-student-video-plan.md). Empty for scripts written before it existed.
    colour_key: list[TermColour] = Field(default_factory=list)

    @property
    def word_count(self) -> int:
        return sum(len(seg.narration.split()) for seg in self.segments)

    @property
    def full_narration(self) -> str:
        return " ".join(seg.narration for seg in self.segments)


# --------------------------------------------------------------------------
# Dialogue scripts (research_notes/dialogue-framework.md)
#
# Two characters talk the idea through: an explainer and a peer who is learning it, like the viewer. Inside each
# CLT-bLM phase the beats follow the five-step tutoring frame (Graesser, Person & Magliano 1995): question ->
# the peer's answer -> the explainer's feedback -> building the answer together -> checking understanding. These
# are subclasses, so the monologue schema the writer fills in is unchanged, and every stage that takes a Script
# takes a DialogueScript too.
# --------------------------------------------------------------------------

Speaker = Literal["explainer", "peer"]

# question:  a deep question (why / how / what-if / compare) about the idea
# answer:    the peer's first answer: partial, or a misconception (then `misconception` is true)
# feedback:  the explainer says what is right or wrong in the answer and explains why
# build:     the two work toward the full answer, one step per beat
# predict:   a line to the viewer: guess before the answer is shown
# check:     the peer restates the idea in their own words; the explainer confirms or sharpens it
# objective: the explainer states what the viewer will be able to do (the initiate phase)
TutorStep = Literal["question", "answer", "feedback", "build", "predict", "check", "objective"]


class DialogueBeat(Beat):
    speaker: Speaker
    step: TutorStep
    # True when this line voices a wrong idea. The explainer's next line corrects it, with the reason.
    misconception: bool


class DialogueSegment(Segment):
    beats: list[DialogueBeat] = Field(min_length=1)


class DialogueScript(Script):
    segments: list[DialogueSegment]
    style: Literal["dialogue"]


# A dialogue whose lines are drawn with the visual template library (plan/visual-template-library-plan.md):
# each beat also lists the template calls that draw it (animation_agent/visuals). Subclasses again, so the
# schema the writer fills in without templates is unchanged.


class TemplatedDialogueBeat(DialogueBeat):
    # Calls on the visual templates that draw this line, e.g. 'arr.bisect_check(target=9)'. [] keeps the
    # picture as it is. A segment whose beats all have [] is drawn by LLM-written code from `visual`, as before.
    draw: list[str]


class TemplatedDialogueSegment(DialogueSegment):
    beats: list[TemplatedDialogueBeat] = Field(min_length=1)
    # How the segment is drawn: "templates" (its calls, after what earlier segments left on screen) or "code"
    # (LLM-written Manim from each beat's `visual`). None in scripts written before storyboards: templates when
    # any beat has calls.
    drawn: Literal["templates", "code"] | None = None

    @property
    def drawn_by(self) -> str:
        return self.drawn or ("templates" if any(b.draw for b in self.beats) else "code")


class TemplatedDialogueScript(DialogueScript):
    segments: list[TemplatedDialogueSegment]
    visuals: Literal["templates"]
    # the instructional sequence it was written to (script_generation_agent/sequence.py): {"name", "reason"}, and since
    # the explanation emphasis {"emphasis", "words", "length"} (storyboard_plan.length_verdict); empty for scripts
    # written before sequences existed
    sequence: dict[str, str | int] = Field(default_factory=dict)


def load_script(json_text: str) -> Script:
    """A script.json as the class it was written as: a DialogueScript when it says so, else a Script."""
    import json

    data = json.loads(json_text)
    schema: type[Script] = Script
    if isinstance(data, dict) and data.get("style") == "dialogue":
        schema = TemplatedDialogueScript if data.get("visuals") == "templates" else DialogueScript
    return schema.model_validate(data)


# The part of the 9:16 frame Manim draws: all of it, or the top 70% when a dialogue band sits underneath.
FrameName = Literal["full", "dialogue"]


class RenderBeat(Beat):
    # A line's template calls (TemplatedDialogueBeat.draw), kept for the renderer; [] for scripts without them.
    draw: list[str] = Field(default_factory=list)


class RenderSegment(Segment):
    """A segment as the animation stage sees it: with the video's colour key, so every codegen and repair prompt
    carries it and a changed key invalidates the segment's render cache, and with the frame it is drawn in."""

    beats: list[RenderBeat] = Field(min_length=1)
    colour_key: list[TermColour] = Field(default_factory=list)
    frame: FrameName = "full"
    # Drawn from template calls (TemplatedDialogueSegment.drawn_by), after replaying `carried`: every call of the
    # template segments before it, so the picture continues from where the last segment ended.
    templates: bool = False
    carried: list[str] = Field(default_factory=list)


class CritiqueScore(BaseModel):
    pedagogical_coherence: int = Field(ge=0, le=10)
    conceptual_accuracy: int = Field(ge=0, le=10)
    learner_appropriateness: int = Field(ge=0, le=10)
    # None only for critiques written before this dimension existed.
    visual_alignment: int | None = Field(default=None, ge=0, le=10)
    issues: list[str] = Field(default_factory=list)

    @property
    def min_score(self) -> int:
        scores = [
            self.pedagogical_coherence,
            self.conceptual_accuracy,
            self.learner_appropriateness,
        ]
        if self.visual_alignment is not None:
            scores.append(self.visual_alignment)
        return min(scores)


class CritiqueResult(BaseModel):
    ku_id: str
    rounds: list[CritiqueScore] = Field(default_factory=list)
    passed: bool = False


# --------------------------------------------------------------------------
# Stage 4/5 — TTS + Animation
# --------------------------------------------------------------------------

# spec_template: drawn from the script's template calls (animation_agent/visuals), no LLM code.
RenderTier = Literal["spec_template", "llm_first_try", "llm_repaired", "llm_regenerated", "template_fallback"]


class WordTiming(BaseModel):
    word: str
    start: float
    end: float


class SegmentAudio(BaseModel):
    segment_index: int
    wav_path: str
    duration_seconds: float
    srt_start: float
    srt_end: float
    # Per-beat durations (sum == duration_seconds); empty for pre-beat runs.
    beat_durations: list[float] = Field(default_factory=list)
    # Per beat, each spoken word with its start and end in seconds from the start of that beat (the burned-in
    # captions of dialogue videos follow them). Empty when the backend gives no word timings.
    beat_words: list[list[WordTiming]] = Field(default_factory=list)


class RenderResult(BaseModel):
    segment_index: int
    tier: RenderTier
    attempts: int
    render_seconds: float
    video_path: str | None = None
    error: str | None = None
    # Visual Critic (Code2Video-inspired grid-anchored layout pass, run once
    # after any successful LLM-tier render — see animation_agent/visual_critic.py).
    visual_repair_applied: bool = False
    visual_issues_remaining: list[str] = Field(default_factory=list)
    # Plugin names (`module.Name`, see animation_agent/plugins.py) the final scene imports, and
    # every one any attempt imported: which plugins get used, and which keep failing.
    plugins_used: list[str] = Field(default_factory=list)
    plugins_tried: list[str] = Field(default_factory=list)
    # Why a segment with template calls was drawn by LLM code instead (its calls failed to render).
    spec_fallback_reason: str | None = None


# Thin list wrappers so scripts/generate_shorts.py can round-trip
# per-segment lists through RunDir.save_json/load_json (which take a single
# BaseModel) without reaching for a separate TypeAdapter call site.
class SegmentAudioList(BaseModel):
    items: list[SegmentAudio]


class RenderResultList(BaseModel):
    items: list[RenderResult]


# --------------------------------------------------------------------------
# Stage 7 — Run manifest (cost / time accounting for the report)
# --------------------------------------------------------------------------


class LLMCallRecord(BaseModel):
    stage: str  # e.g. "extract_kus", "write_script", "critique", "manim_codegen"
    ku_id: str | None = None
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0
    wall_seconds: float = 0.0
    finished_at: float = 0.0  # unix time the response arrived (0: recorded before this field)


class RunManifest(BaseModel):
    run_id: str
    course_name: str | None = None
    llm_calls: list[LLMCallRecord] = Field(default_factory=list)

    def total_cost_usd(self, price_per_mtok: dict[str, tuple[float, float]], cache_read_share: dict[str, float] | None = None) -> float:
        """price_per_mtok maps model -> (input_$_per_mtok, output_$_per_mtok); cache_read_share maps model -> its cache
        reads' share of the input price (0.1 for a model it doesn't name). Cache writes are 1.25x input."""
        total = 0.0
        for call in self.llm_calls:
            in_price, out_price = price_per_mtok.get(call.model, (0.0, 0.0))
            total += (call.input_tokens / 1_000_000) * in_price
            total += (call.output_tokens / 1_000_000) * out_price
            total += (call.cache_read_tokens / 1_000_000) * in_price * (cache_read_share or {}).get(call.model, 0.1)
            total += (call.cache_creation_tokens / 1_000_000) * in_price * 1.25
        return total
