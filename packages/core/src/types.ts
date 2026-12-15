import type { LearningSession } from "./learning";
/**
 * Shared types. The "fixture" half mirrors packages/common/syllabyte_common/learner.py
 * (keep both in sync); the rest are app-state and view models. From Phase 1 the API
 * types are generated from FastAPI's OpenAPI schema and must match these shapes.
 */

export type Level = 1 | 2 | 3;
export type Confidence = "guess" | "pretty" | "certain";
export type Choice = number | "not_sure";
export type ItemContext =
  | "checkpoint" | "next_session" | "prove_it" | "retention"
  /** the per-KU item bank: Week 0 baseline, pre-lecture checks and review questions */
  | "assessment";
/** Bloom's taxonomy level of a Knowledge Unit (mirrors syllabyte_common.models.BloomLevel). */
export type BloomLevel = "remember" | "understand" | "apply" | "analyze" | "evaluate" | "create";
/** Tier of an item in the per-KU bank: basic = Remember/Understand, applied = Apply/Analyze, advanced = Evaluate/Create. */
export type ItemTier = "basic" | "applied" | "advanced";
export type ReviewStatus = "unreviewed" | "approved" | "flagged" | "hidden";
export type TailoringKind = "left_out" | "added" | "set_to";
export type Condition = "A" | "B";

// ---------------------------------------------------------------- fixtures

export interface SlideRef {
  deck_name: string;
  slide_number: number;
}

export interface Item {
  id: string;
  ku_id: string | null;
  topic_id: string;
  context: ItemContext;
  stem: string;
  options: string[];
  correct_index: number;
  allows_not_sure: boolean;
  explanation: string;
  hint: string | null;
  /** IRT difficulty (β), logit scale */
  difficulty_prior: number;
  /** IRT discrimination (α); fixed at 1 until post-pilot calibration */
  discrimination: number;
  /** per-KU item bank tier; null on the legacy onboarding / re-check / video items */
  tier: ItemTier | null;
  source_refs: SlideRef[];
  /** the graph or chart the question asks the student to read, as SVG (assessment_agent/question_figure.py) */
  figure_svg?: string | null;
  /** the same figure in words, for a screen reader */
  figure_alt?: string | null;
}

/** A topic is a lecture (plan/per-ku-profiling-plan.md D2): the unit one CAT ability is estimated for. */
export interface Topic {
  /** "lecture-<n>" */
  id: string;
  title: string;
  ku_ids: string[];
  first_lecture: number;
}

export interface Lecture {
  /** the lecture's id; with uploaded slides it stays the same when a lecture is placed before it */
  n: number;
  /** teaching order, 1 = first (plan/slide-uploads-plan.md V1); absent = `n` */
  position?: number;
  title: string;
  week: number;
  /** its slides are still being analyzed, so its topics are not known yet (uploaded courses) */
  pending?: boolean;
  slide_start: number;
  slide_end: number;
}

export interface KuEntry {
  id: string;
  title: string;
  short_title: string;
  topic_id: string;
  lecture_n: number;
  video_id: string | null;
  bloom_level: BloomLevel;
  /** ids of the KUs this one builds on (the Knowledge Unit Graph is a DAG) */
  prerequisites: string[];
  /**
   * The difficulty (beta) of a question at each tier, set when the KU is extracted (plan/slide-uploads-plan.md V4),
   * so a level can be read and a question chosen before any question on the KU is written. Absent: read off the
   * KU's own bank items.
   */
  tier_difficulty?: Record<ItemTier, number>;
  /**
   * What the KU is about, in one line that gives none of its content away: the lecture page shows it while the
   * check's questions are written, just before the check measures what the student already knows. Absent on KUs
   * processed before it was added (2026-12), and when none was written.
   */
  teaser?: string;
}

export interface CourseConfig {
  playlist_max_videos: number;
  playlist_max_seconds: number;
  next_session_min_hours: number;
  next_session_max_per_visit: number;
  next_session_expiry_days: number;
  retention_due_days: number;
  retention_delay_days: number;
  reveal_retention_scores_after_week_14: boolean;
  // Adaptive assessment (plan/per-ku-profiling-plan.md D7-D13); mirrors CourseConfig in learner.py.
  cat_start_theta: number;
  /** a topic is a lecture */
  cat_items_per_topic: number;
  /** the baseline before any video */
  cat_week0_length: number;
  /** how many of the first lectures the baseline covers */
  cat_week0_lectures: number;
  /** items on the lecture about to start */
  cat_prelecture_new: number;
  /** items from earlier lectures, aimed where theta is least certain */
  cat_prelecture_review: number;
  /** an answer given after a hint is scored as the item made this much easier */
  irt_hint_beta_shift: number;
  /** left a video before this share of it: it goes back to the top of the playlist */
  refresher_dropoff_fraction: number;
  /** watched this many times: queue it as a refresher */
  refresher_replay_count: number;
  upcoming_lecture_override: number | null;
  /**
   * A lecture opens when the one before it is complete (logic/unlock.ts) instead of by calendar week. On for uploaded
   * courses; absent/false: the week decides (the demo).
   */
  unlock_by_completion?: boolean;
  /** with it: the quiz inside each video must be answered too (on unless false) */
  unlock_requires_quizzes?: boolean;
  /**
   * Questions are written when a sitting needs them (plan/slide-uploads-plan.md V4, V5): each question goes to the
   * lecture's least-asked KU (ties: the most depended on) at the tier nearest the student's ability, and the sitting
   * names the (KU, tier) it is waiting for when no saved question fits. Absent/false: the demo's complete bank.
   */
  questions_on_demand?: boolean;
  /**
   * Whether a student picks how a lecture's videos explain things (More intuition / Balanced / More formal) before its
   * check (plan/explanation-emphasis-plan.md). Absent or true: they do. False: no picker is offered, so a check with
   * no choice makes balanced videos, which are the videos from before the feature existed; a choice already made is
   * kept. The server sets it from SYLLABYTE_EXPLANATION_EMPHASIS.
   */
  explanation_emphasis?: boolean;
  /**
   * Whether a student picks how the videos' two characters talk (plan/dialogue-tone-plan.md): casual (the Gen-Z
   * dialogue) or academic (no slang, no jokes). Absent or true: they do, on the profile screen. False: the setting is
   * hidden and a new choice is refused; a choice already made is kept. The server sets it from SYLLABYTE_DIALOGUE_TONE.
   */
  dialogue_tone?: boolean;
}

/**
 * One questionnaire battery's answers (plan/study-instruments-plan.md). Only the baseline is asked now; "module"
 * batteries were dropped 2026-12-07 and appear only in answers given before then.
 */
export interface BatteryRecord {
  id: string;
  kind: "baseline" | "module";
  /** INSTRUMENTS_VERSION the answers were given under */
  version: string;
  /** when it became due: sign-up for the baseline, the module's end for a module battery */
  opened_at: number;
  started_at: number | null;
  submitted_at: number | null;
  /** "Not now" hides it until the next visit (I9) */
  snoozed_visit: string | null;
  /** item id -> answer; null = skipped on purpose (I10); absent = not reached */
  answers: Record<string, number | string | null>;
}

export interface Course {
  id: string;
  code: string;
  name: string;
  eyebrow: string;
  syllabus_summary: string;
  config: CourseConfig;
  topics: Topic[];
  lectures: Lecture[];
  kus: KuEntry[];
}

export interface SegmentSpan {
  phase: "prepare" | "initiate" | "deliver" | "end";
  start: number;
  end: number;
}

export interface Checkpoint {
  t: number;
  rewatch_from: number;
  item_id: string;
}

export interface Claim {
  idx: number;
  text: string;
  segment_idx: number;
  slide_refs: SlideRef[];
  lecture_clip: string | null;
}

export interface TailoringSkeleton {
  kind: TailoringKind;
  what: string;
  dimension: "recap" | "example" | "support";
  /** the KU whose answers the receipt cites for this row */
  evidence_ku_id: string | null;
}

export interface SentenceFrame {
  template: string;
  answers: string[];
}

export interface TranscriptRow {
  t: number;
  narration: string;
  visual: string | null;
  /** who says the line, in a dialogue video (the character's name) */
  speaker?: string | null;
}

/** A technical term the video says, which the student can tap for its definition (assessment_agent/glossary.py). */
export interface VideoTerm {
  term: string;
  /** at most about 30 plain words */
  definition: string;
  /** the slide that defines or uses it */
  slide: number | null;
  /** [start, end] in seconds of each time the video says it */
  spans: [number, number][];
}

export interface Video {
  id: string;
  ku_id: string;
  title: string;
  short_title: string;
  topic_id: string;
  lecture_n: number;
  file_level: Level;
  duration_s: number;
  video_url: string;
  poster_url: string;
  vtt_url: string;
  segments: SegmentSpan[];
  checkpoint: Checkpoint;
  next_session_item_id: string;
  prove_it_item_id: string;
  sentence_frame: SentenceFrame;
  claims: Claim[];
  tailoring: Record<"1" | "2" | "3", TailoringSkeleton[]>;
  transcript: TranscriptRow[];
  /** dialogue videos draw their own captions, so players don't overlay the transcript */
  captions_burned_in?: boolean;
  source_slides: number[];
  prerequisite_titles: string[];
  review_status: ReviewStatus;
  /** the terms a student can tap while it plays; absent on videos made before terms were added */
  terms?: VideoTerm[];
}

/** When a lecture opened for a student and when they completed it (logic/unlock.ts). */
export interface LectureProgressRecord {
  opened_at: number;
  completed_at?: number;
  /** set when a researcher did it instead of the rule */
  opened_by?: { by: "researcher"; reason: string };
  completed_by?: { by: "researcher"; reason: string };
}

export interface Fixtures {
  course: Course;
  items: Item[];
  videos: Video[];
  slides: Record<string, string>;
  /** questions that could not be written (the worker gave up): a sitting waiting for one says so */
  question_failures?: QuestionNeed[];
  /** KUs whose video for this student could not be made (server only): no lecture waits for them */
  video_failures?: string[];
  /** clips made so far that address a misconception (server only; see MisconceptionClip) */
  misconception_clips?: MisconceptionClip[];
}

/**
 * A short video made on demand to address one misconception (plan/engagement-feedback-implementation-plan.md,
 * "Misconception clips"): a checkpoint question answered wrong with "Certain", for the option chosen. One clip per
 * question and wrong option, shared by every student who makes that mistake.
 */
export interface MisconceptionClip {
  /** `${item_id}|${choice}` */
  key: string;
  item_id: string;
  choice: number;
  /** the clip, with urls the server signed for the student */
  video: Video;
  /** a follow-up question on the same idea (the clip's own checkpoint question), or null */
  check_item: Item | null;
  /** Original question, kept from the request even if the lesson's questions later change. */
  source_question?: string;
}

export interface MisconceptionVideoView {
  request: MisconceptionRequest;
  clip: MisconceptionClip;
  item_title: string;
  question: string;
}

/** A student's request for a misconception clip, and what they did with it. */
export interface MisconceptionRequest {
  id: string;
  /** the clip it waits for: `${item_id}|${choice}` */
  key: string;
  item_id: string;
  choice: number;
  /** the video whose checkpoint was answered, and its KU and level (the clip is made at that level) */
  video_id: string;
  ku_id: string;
  level: Level;
  session_id: string | null;
  requested_at: number;
  /** first time the app offered it (null: not yet) */
  offered_at: number | null;
  /** "later" can still become "watched" */
  action: "watched" | "later" | null;
  action_at: number | null;
  /** the follow-up question after watching, answered once */
  follow_up: { choice: number; correct: boolean; at: number } | null;
}

/** A question a sitting is waiting for: a KU at a tier, with no saved question the student has not seen. */
export interface QuestionNeed {
  ku_id: string;
  tier: ItemTier;
}

// ------------------------------------------------------------ app state

export interface ResponseRecord {
  attempt_id?: string;
  learning_session_id?: string;
  id: string;
  item_id: string;
  topic_id: string;
  video_id: string | null;
  context: ItemContext;
  choice: Choice;
  /** null when choice is "not_sure" */
  correct: boolean | null;
  confidence: Confidence | null;
  hint_used: boolean;
  latency_ms: number;
  at: number;
}

/** "slides_added": a KU from slides added after its lecture's levels were set (plan/slide-uploads-plan.md U10) */
export type LevelCause = "baseline" | "lecture_check" | "student" | "reset" | "use_suggested" | "pick_all" | "slides_added";

export interface LevelChange {
  level: Level;
  source: "model" | "student";
  at: number;
  cause: LevelCause;
}

/** One KU's level: published at lecture boundaries or its uploaded precheck answer; correctable by the student. */
export interface KuLevel {
  ku_id: string;
  level: Level;
  source: "model" | "student";
  /** what the model would set now; used by "Use suggested level" */
  suggested_level: Level;
  /** a template over the stored answers (plan §2 rule 4) */
  reason: string;
  /** nothing answered anywhere yet (dashed card on My levels) */
  not_checked: boolean;
  /** the level rests on other lectures' answers: this lecture has not been asked about yet */
  provisional: boolean;
  history: LevelChange[];
}

export type PlaylistTag = "gap" | "new" | "refresher" | "you_added";

export interface PlaylistEntry {
  id: string;
  video_id: string;
  tag: PlaylistTag;
  state: "todo" | "watched" | "skipped";
  skip_reason: string | null;
  /** position in the suggested order */
  pos: number;
}

export interface WatchRecord {
  first_at: number;
  last_at: number;
  views: number;
}

export type Jol = "yes" | "maybe" | "no";

export interface NextSessionTask {
  id: string;
  video_id: string;
  item_id: string;
  jol: Jol | null;
  due_after: number;
  expires_at: number;
  done: boolean;
  /** the student rated a correct checkpoint answer "Guessing" */
  flagged_guess: boolean;
  result: { choice: number; correct: boolean; at: number } | null;
}

export interface ClaimVerdictRecord {
  video_id: string;
  claim_idx: number;
  verdict: "matches" | "mismatch";
  note: string;
  at: number;
}

/** What's wrong with a video (the player's report sheet, and the report form in settings). */
export type ReportCategory = "fact" | "picture" | "captions" | "layout" | "other";
/** What's wrong with a quiz question. */
export type QuestionReportCategory = "answer_wrong" | "unclear" | "not_in_slides" | "display" | "other";
/** A problem with the app itself. */
export type AppReportCategory = "bug" | "upload" | "other";
export type ProblemCategory = ReportCategory | QuestionReportCategory | AppReportCategory;
/** What a report is about. */
export type ReportTarget = "video" | "question" | "app";

/** A student's error report (consent text: "you can report the error in the app"). */
export interface ReportRecord {
  id: string;
  /** missing on reports from before questions and the app could be reported: those are about a video */
  target?: ReportTarget;
  /** the video reported; "" when the report is about a question or the app */
  video_id: string;
  /** the question reported (target "question") */
  item_id?: string;
  category: ProblemCategory;
  /** where in the video, in seconds; null when the student didn't say */
  video_t: number | null;
  note: string;
  /** the screen the student came from (target "app"), when the app knows it */
  screen?: string;
  /** what was reported, as the student saw it then (a video's title, a question's stem), so the report still reads
   *  after a bank or video is remade; missing on older reports */
  about?: string;
  lecture_n?: number | null;
  status: "open" | "resolved";
  at: number;
}

export interface NoteRecord {
  id: string;
  video_id: string;
  video_t: number;
  text: string;
  at: number;
}

export interface SelfExplanationRecord {
  video_id: string;
  mode: "frame" | "free";
  blanks: string[];
  text: string;
  at: number;
}

export type Difficulty = "too_easy" | "just_right" | "too_hard";

/** How far into a video the student has ever got (drives "pick up where you left off", plan D13). */
export interface ProgressRecord {
  max_t: number;
  duration_s: number;
  last_at: number;
}

/** One adaptive sitting: the Week 0 baseline or a pre-lecture check (plan D8). */
export interface SittingState {
  id: string;
  kind: "week0" | "lecture";
  lecture_n: number | null;
  /** ids of the items answered so far, in order; a sitting is just its plan and these */
  answered_ids: string[];
  started_at: number;
  finished_at: number | null;
  skipped: boolean;
  /** the lecture week it was finished in */
  week: number | null;
  /** the baseline only: the lectures it covers, fixed at its first answer (plan/slide-uploads-plan.md U9) */
  lectures?: number[] | null;
  /** Uploaded prechecks settle each KU once, allowing its video to start before the sitting ends. */
  settled_ku_ids?: string[];
  /** Level changes collected while individual KUs settle, shown when the check finishes. */
  level_updates?: LevelUpdate[];
  /**
   * How this sitting's videos explain things, chosen by the student before its first answer and fixed after it
   * (plan/explanation-emphasis-plan.md). Missing on sittings from before the choice existed: they count as balanced.
   */
  emphasis?: Emphasis;
  /** a researcher's changes to `emphasis` after it was fixed, oldest first (support cases; apps/server/src/emphasis.ts) */
  emphasis_changes?: { from: Emphasis | null; to: Emphasis; at: number; by: "researcher" }[];
  /**
   * How this sitting's videos' characters talk (plan/dialogue-tone-plan.md): the student's setting at its first answer
   * (or when it ended without one), fixed from then on. A later change of setting reaches the next lecture. Missing on
   * sittings not started yet, and on ones from before tones were fixed: their videos follow the setting.
   */
  tone?: Tone;
}

/** What a student asks videos to stress: intuition, a balance, or formal detail (plan/explanation-emphasis-plan.md). */
export type Emphasis = "intuition" | "balanced" | "formal";
export const EMPHASES: readonly Emphasis[] = ["intuition", "balanced", "formal"];

/** How the videos' characters talk (plan/dialogue-tone-plan.md): casual, the Gen-Z dialogue, or academic. */
export type Tone = "casual" | "academic";
export const TONES: readonly Tone[] = ["casual", "academic"];

/** A KU level that moved at a lecture boundary: one row of the "What changed and why" card. */
export interface LevelUpdate {
  ku_id: string;
  from: Level;
  to: Level;
  direction: "up" | "down";
  /** a template over the stored counts */
  reason: string;
}

export interface PendingLevelUpdates {
  id: string;
  lecture_n: number;
  at: number;
  updates: LevelUpdate[];
  seen: boolean;
}

export interface PlaylistState {
  entries: PlaylistEntry[];
  manual_order: string[] | null;
  built_at_week: number;
}

export interface AppSettings {
  captions: boolean;
  weekly_email: boolean;
  /** how the characters talk in the videos of the lectures started from now on (plan/dialogue-tone-plan.md); missing = casual */
  dialogue_tone?: Tone;
}

export type EventVerb =
  | "consent_given" | "cat_answered" | "cat_finished" | "level_suggested" | "levels_updated" | "level_kept" | "level_corrected"
  | "playlist_viewed" | "reordered" | "skipped" | "skip_reason" | "undo" | "prove_it_result"
  | "video_play" | "video_pause" | "video_seek" | "video_ended" | "speed_changed" | "captions_toggled"
  | "transcript_opened" | "note_saved" | "note_deleted" | "checkpoint_shown" | "checkpoint_answered" | "checkpoint_skipped"
  | "hint_used" | "rewatch_part" | "receipt_opened" | "full_version_requested" | "about_opened"
  | "claim_slide_viewed" | "claim_verdict" | "error_reported" | "difficulty_rated" | "jol_answered"
  | "self_explanation_saved" | "next_session_answered" | "course_video_added" | "data_downloaded" | "model_reset"
  | "study_shown" | "study_started" | "study_submitted" | "study_snoozed" | "terms_opened" | "term_opened"
  | "emphasis_chosen" | "tone_chosen" | "pause_ended";

export interface AppEvent {
  id: string;
  verb: EventVerb;
  object: { type: string; id?: string };
  result?: Record<string, unknown>;
  context: {
    screen: string;
    device: "mobile" | "desktop";
    orientation: "portrait" | "landscape";
    condition: Condition;
    participant_code: string | null;
    week: number;
    /**
     * The course the student was in when it happened (a student can be in several). Null on events about the student
     * rather than a course (consent, their data download, the questionnaires). Absent on events from before a
     * student could be in several courses and not yet filled in (apps/server/src/state.ts does it when it migrates).
     */
    course_id?: string | null;
  };
  /** when it happened: the phone's clock for its own events (sent later in batches), else the server's */
  timestamp: string;
  /** when the server received a phone event; absent on events logged where they happened */
  received_at?: string;
  /** the phone's clock was implausible (ahead of the server, or long behind): `timestamp` is the receipt time instead */
  clock_anomaly?: boolean;
  /** a phone event from before events carried their own id and time: `timestamp` is when it was received */
  legacy?: boolean;
}

export interface DemoState {
  v: 2;
  clock_offset_ms: number;
  semester_start: number;
  participant_code: string | null;
  consent: null | "research" | "no_research";
  condition: Condition;
  /** the student set one level for everything instead of taking the baseline ("Pick my own level") */
  picked_own: boolean;
  /** adaptive sittings by id: "week0" and "lecture-<n>" */
  sittings: Record<string, SittingState>;
  /** the published level of every KU; changes only at lecture boundaries or when the student corrects it */
  levels: Record<string, KuLevel>;
  /** the level each KU's video was made at for this student; a video is made once and never remade (D15) */
  made: Record<string, Level>;
  /** the emphasis each KU's video was made with, beside `made` (missing = balanced; older states have none) */
  made_emphasis?: Record<string, Emphasis>;
  /** the tone each KU's video was made in, beside `made` (missing = casual; plan/dialogue-tone-plan.md) */
  made_tone?: Record<string, Tone>;
  progress: Record<string, ProgressRecord>;
  /** "What changed and why" cards, newest last */
  level_updates: PendingLevelUpdates[];
  /** demo override: the lecture treated as upcoming (null = from the schedule) */
  upcoming_lecture: number | null;
  /** when each lecture opened and was completed, by lecture number (logic/unlock.ts; missing on older states) */
  lecture_progress?: Record<number, LectureProgressRecord>;
  responses: ResponseRecord[];
  learning_sessions: Record<string, LearningSession>;
  /** clips requested to address misconceptions (plan: "Misconception clips"); missing on older states */
  misconception_requests: MisconceptionRequest[];
  playlist: PlaylistState;
  watched: Record<string, WatchRecord>;
  next_session: NextSessionTask[];
  visit: { id: string; handled: number };
  claims: Record<string, ClaimVerdictRecord>;
  reports: ReportRecord[];
  notes: NoteRecord[];
  self_explanations: SelfExplanationRecord[];
  difficulty: Record<string, Difficulty>;
  review: Record<string, ReviewStatus>;
  added_videos: string[];
  /** videos skipped as "I already know this" with the prove-it passed */
  known_videos: string[];
  /** models archived by "Reset my model" (kept for the study, plan Q30) */
  archived_models: { at: number; levels: Record<string, KuLevel>; assessment_responses: ResponseRecord[] }[];
  settings: AppSettings;
  events: AppEvent[];
  /** questionnaire batteries by id ("baseline", "module-1", ...), research participants only */
  study: Record<string, BatteryRecord>;
  /** one-time UI flags */
  flags: Record<string, boolean>;
}

// ------------------------------------------------------------- view models

export type ServedLevel = Level;

export interface VideoCardView {
  entry_id: string | null;
  video_id: string;
  title: string;
  lecture_n: number;
  duration_s: number;
  poster_url: string;
  tag: PlaylistTag | null;
  state: "todo" | "watched" | "skipped";
  ku_id: string;
  /** the lecture (topic) this video belongs to */
  topic_id: string;
  topic_title: string;
  /** the level the student's KU is at now */
  level: Level;
  /** the level this video was made at for the student; null until it has been made (a video is made once, D15) */
  made_level: Level | null;
  /** the level of the file actually served (fallback toward more support) */
  served_level: Level;
  fallback_note: string | null;
  review_status: ReviewStatus;
  skip_reason: string | null;
}

export interface PlaylistView {
  overall_level: Level | null;
  cards: VideoCardView[];
  skipped: VideoCardView[];
  why: string;
  manual: boolean;
  total_seconds: number;
  watched_count: number;
  upcoming_lecture: number;
  current_entry_id: string | null;
  empty_message: string | null;
  /** the check before the upcoming lecture's videos, when one is due */
  precheck: PrecheckView | null;
}

export interface TailoringRow {
  kind: TailoringKind;
  what: string;
  why: string;
}

export interface ClaimView extends Claim {
  verdict: "matches" | "mismatch" | null;
  note: string;
  slide_urls: { slide: number; url: string; text: string }[];
  /** [start, end] seconds of this claim's segment in the video */
  span: [number, number];
}

export interface VariantView {
  video: Video;
  ku_id: string;
  level: Level;
  made_level: Level | null;
  served_level: Level;
  fallback_note: string | null;
  prototype_note: boolean;
  review_status: ReviewStatus;
  open_reports: number;
  checkpoint_item: Item;
  /** the student has answered this video's quick check before (the phone asks it only the first time) */
  checkpoint_answered: boolean;
  tailoring: TailoringRow[];
  changes_count: number;
  claims: ClaimView[];
  topic_title: string;
  lecture_title: string;
  position: { index: number; total: number } | null;
  next_video: { id: string; title: string } | null;
}

/** One KU on My levels / the start result: its published level and the level its video was made at. */
export interface KuLevelRow {
  ku: KuEntry;
  level: KuLevel;
  made_level: Level | null;
}

export interface LectureLevels {
  lecture: Lecture;
  rows: KuLevelRow[];
}

export interface StartResultView {
  overall_level: Level;
  lectures: LectureLevels[];
  review: { item: Item; choice: Choice | undefined }[];
}

export interface LevelsView {
  overall_level: Level | null;
  lectures: LectureLevels[];
  history_lines: string[];
  baseline_done: boolean;
  /** the lecture whose check updates the levels next, if one is coming */
  next_check: { lecture_n: number; title: string } | null;
  week: number;
}

/** The question a sitting is on, or nothing when it is over. */
export interface SittingView {
  id: string;
  kind: SittingState["kind"];
  lecture_n: number | null;
  /** "Lecture 3 check" */
  label: string;
  total: number;
  answered: number;
  done: boolean;
  current: {
    item: Item;
    lecture_n: number;
    lecture_title: string;
    role: "new" | "review";
  } | null;
  /**
   * The next question is being written (plan/slide-uploads-plan.md V4): "writing" while it is, "failed" when it
   * could not be; null when `current` is set or the sitting is done.
   */
  preparing?: "writing" | "failed" | null;
  /** the question it is waiting for, to ask for it again when it failed */
  waiting_for?: QuestionNeed | null;
  /**
   * An uploaded lecture's check opens only once every one of its topics has its questions written (or was given up on),
   * so the student never waits between questions. Until then: how many topics are ready, with `current` null and
   * `preparing` "writing". Null once the check is open.
   */
  questions_ready?: QuestionsReady | null;
  /** the emphasis chosen for this sitting's videos, or null while not chosen (plan/explanation-emphasis-plan.md) */
  emphasis?: Emphasis | null;
  /** whether the emphasis can still be chosen or changed: only before the sitting's first answer */
  emphasis_open?: boolean;
  /** the student's last choice in this course (their latest sitting with one), to preselect; null before the first */
  last_emphasis?: Emphasis | null;
}

export interface QuestionsReady {
  ready: number;
  total: number;
}

/** The check before the upcoming lecture's videos, shown at the top of the playlist when it is due. */
export interface PrecheckView {
  sitting_id: string;
  lecture_n: number;
  title: string;
  total: number;
  answered: number;
  /** set while the check's questions are still being written: it can't be started yet (SittingView.questions_ready) */
  questions_ready?: QuestionsReady | null;
}

/**
 * What a finished lecture check shows the student (pilot fix list: "pre-check feedback"): a score per topic, then each
 * question with their answer, the right one and its explanation. Never for the baseline: its estimates are the
 * study's covariate and are not shown (plan/condition-b-plan.md B3). The post-test is a separate instructor bank
 * (plan/research-design.md §7.5), so showing these answers does not give it away.
 */
export interface SittingReview {
  sitting_id: string;
  lecture_n: number;
  /** in the order the check first asked about them */
  topics: { ku_id: string | null; title: string; correct: number; total: number }[];
  /** in the order they were asked */
  answers: {
    item_id: string;
    ku_id: string | null;
    topic_title: string;
    stem: string;
    figure_svg?: string | null;
    figure_alt?: string | null;
    options: string[];
    chosen: Choice;
    correct_index: number;
    /** null for "Not sure yet" */
    correct: boolean | null;
    explanation: string;
  }[];
}

/** The "What changed and why" card (plan D11). */
export interface LevelUpdateCard {
  id: string;
  lecture_n: number;
  lecture_title: string;
  updates: (LevelUpdate & { title: string })[];
}

export interface CalibrationView {
  block1: {
    ready: boolean;
    rated: number;
    rows: { confidence: Confidence; label: string; right: number; n: number }[];
    sentences: string[];
  };
  block2: {
    pairs: { video_id: string; title: string; jol: Jol; correct: boolean }[];
    summary: string | null;
  };
}

export interface NextSessionCardView {
  task: NextSessionTask;
  video_title: string;
  item: Item;
  remaining: number;
}

export interface CourseMapRow {
  ku: KuEntry;
  topic_title: string;
  status: "watched" | "in_playlist" | "skipped" | "not_made" | "available";
  video: VideoCardView | null;
  notes: NoteRecord[];
}

export interface CourseMapView {
  lectures: { lecture: Lecture; rows: CourseMapRow[] }[];
}
