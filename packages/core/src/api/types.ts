import type { DriftAnswer, LearningContext, LearningPlaybackInput, LearningCheckInInput, LearningCheckIn, LearningPrompt, LearningReflection, FeedbackAction, PromptAction, SessionEndReason, SessionSummary } from "../learning";
import type { Instrument } from "../content/instruments";
import type {
  AppSettings, BatteryRecord, MisconceptionClip, MisconceptionRequest, MisconceptionVideoView, CalibrationView, Choice, Condition, Confidence, Course, CourseMapView, DemoState, Difficulty, Emphasis, Item,
  AppReportCategory, Jol, KuLevel, Level, LevelsView, LevelUpdateCard, NextSessionCardView, PlaylistView, QuestionReportCategory, ReportCategory,
  SittingReview, SittingView, StartResultView, VariantView,
} from "../types";

/** One report, as the student sends it (content/reports.ts has the words for each category). */
export type ProblemReportInput =
  | { target: "video"; video_id: string; category: ReportCategory; video_t: number | null; note: string }
  | { target: "question"; item_id: string; category: QuestionReportCategory; note: string }
  | { target: "app"; category: AppReportCategory; note: string; screen?: string };

/** What the report form offers to pick from: the course's videos and the questions the student has answered. */
export interface ReportTargetsView {
  /** the videos they have opened, most recent first, then the rest of the course's in lecture order */
  videos: { video_id: string; title: string; lecture_n: number; duration_s: number; last_seen_at: number | null }[];
  /** the questions they have answered, most recent first */
  questions: { item_id: string; stem: string; answered_at: number }[];
}

/**
 * The API contract (plan §6.1). Phase 0 implements it in the browser (mock.ts);
 * Phase 1 implements the same methods over FastAPI. Components only ever call this.
 */
export interface Me {
  course: Course;
  participant_code: string | null;
  consent: DemoState["consent"];
  condition: Condition;
  week: number;
  now: number;
  settings: AppSettings;
  /** the Week 0 baseline is done, or the student set their own levels */
  onboarding_done: boolean;
  /** the baseline has questions to ask: false while an uploaded course has no processed slides yet (U9) */
  baseline_available: boolean;
}

/** A questionnaire battery that is due (plan/study-instruments-plan.md I9). */
export interface StudyTaskView {
  battery_id: string;
  title: string;
  minutes: number;
  started: boolean;
}

export interface BatteryView {
  id: string;
  kind: BatteryRecord["kind"];
  title: string;
  /** what this participant is asked, in order (trust only for Condition A) */
  instruments: Instrument[];
  answers: BatteryRecord["answers"];
  submitted: boolean;
}

export interface CheckpointAnswerInput {
  attemptId?: string;
  learning?: LearningContext;
  videoId: string;
  choice: number;
  confidence: Confidence;
  hintUsed: boolean;
  latencyMs: number;
}

export interface Api {
  /** Saves a playback snapshot (cumulative, so retries and reordering are harmless). `completedNow`: this one made the video
   *  count as watched (90% unique coverage), so screens should refresh. */
  recordLearningPlayback(input: LearningPlaybackInput): Promise<{ completedNow: boolean }>;
  postLearningCheckIn(input: LearningCheckInInput): Promise<LearningCheckIn>;
  recordLearningFeedbackAction(context: LearningContext, checkInId: string, action: FeedbackAction): Promise<void>;
  getLearningReflection(context: LearningContext): Promise<LearningReflection>;
  /** Misconception clips that are made and not yet watched, oldest first (plan: "Misconception clips"). */
  getMisconceptionClips(context: LearningContext): Promise<{ request: MisconceptionRequest; clip: MisconceptionClip; item_title: string }[]>;
  /** This student's saved explanations for one lecture, including clips already watched. */
  getLectureMisconceptionVideos(lectureN: number): Promise<MisconceptionVideoView[]>;
  respondToMisconceptionClip(context: LearningContext, requestId: string, response: { offered?: boolean; action?: "watched" | "later" }): Promise<void>;
  answerMisconceptionCheck(context: LearningContext, requestId: string, choice: number): Promise<{ correct: boolean; correct_index: number; explanation: string }>;
  /** The student came back to the app after `seconds` away, on `videoId` (null: not on a video). */
  recordLearningAway(context: LearningContext, input: { id: string; seconds: number; videoId: string | null }): Promise<void>;
  /** The feed is still open with the app in front (sent about once a minute): the session must not end as idle. Says
   *  whether it had already ended (e.g. no keep-alive got through for 10 minutes), so the phone can start a new one. */
  keepLearningSessionOpen(context: LearningContext): Promise<{ ended: boolean }>;
  /** A decision point (moved to the next video, came back to the app): the prompt to offer now, if any. Call it after the
   *  playback saves of the page left behind have been acknowledged. */
  evaluateLearningBoundary(context: LearningContext, input: { reason: "next_video" | "return"; videoId: string }): Promise<LearningPrompt | null>;
  respondToLearningPrompt(context: LearningContext, promptId: string, response: { answer?: DriftAnswer; action?: PromptAction; target?: string }): Promise<void>;
  /** Ends a session; returns the reflection to show, or null when there is nothing worth reflecting on. */
  finishLearningSession(context: LearningContext, reason: SessionEndReason): Promise<SessionSummary | null>;
  /** The latest session reflection not yet seen (ending sessions left idle for 10 minutes first), or null. */
  getPendingReflection(): Promise<SessionSummary | null>;
  dismissReflection(sessionId: string): Promise<void>;
  // session / first run
  getMe(): Promise<Me>;
  postConsent(research: boolean): Promise<void>;
  withdrawFromResearch(deletePast: boolean): Promise<void>;
  updateSettings(patch: Partial<AppSettings>): Promise<void>;

  // adaptive sittings: the Week 0 baseline ("week0") and the check before a lecture ("lecture-<n>"), plan D8
  getSitting(id: string): Promise<SittingView>;
  /** Locks the answer: there is no going back inside a sitting (D9). Must be for the question the sitting is on. */
  answerSitting(id: string, itemId: string, choice: Choice, latencyMs: number): Promise<void>;
  /** Ends the sitting and publishes the levels (D11). */
  finishSitting(id: string): Promise<void>;
  skipSitting(id: string): Promise<void>;
  /**
   * How the sitting's videos should explain things (plan/explanation-emphasis-plan.md). Only before its first answer:
   * after it, or once it ended, it throws. A sitting answered without one counts as balanced.
   */
  setSittingEmphasis(id: string, emphasis: Emphasis): Promise<void>;
  /** A finished lecture check's score per topic and its answers with explanations; null for the baseline or a check not finished. */
  getSittingReview(id: string): Promise<SittingReview | null>;
  pickAllLevels(level: Level, fromQuestion: number): Promise<void>;
  getStartResult(): Promise<StartResultView>;
  keepLevels(): Promise<void>;

  // levels
  getLevels(): Promise<LevelsView>;
  correctLevel(kuId: string, level: Level, reasonChip: string | null, note: string, sourceScreen: string): Promise<{ previous: KuLevel }>;
  restoreLevel(previous: KuLevel): Promise<void>;
  useSuggestedLevel(kuId: string): Promise<void>;
  getCalibration(): Promise<CalibrationView>;
  /** The "What changed and why" card for the newest unseen lecture boundary, if any. */
  getLevelUpdates(): Promise<LevelUpdateCard | null>;
  dismissLevelUpdates(id: string): Promise<void>;

  // playlist
  getPlaylist(): Promise<PlaylistView>;
  reorder(entryIds: string[]): Promise<void>;
  resetOrder(): Promise<void>;
  skip(entryId: string): Promise<void>;
  undoSkip(entryId: string): Promise<void>;
  setSkipReason(entryId: string, reason: string): Promise<void>;
  getProveIt(videoId: string): Promise<Item>;
  answerProveIt(entryId: string, choice: Choice): Promise<{ pass: boolean }>;
  keepSkipped(entryId: string): Promise<void>;
  getNextSession(): Promise<NextSessionCardView | null>;
  answerNextSession(taskId: string, choice: number): Promise<{ correct: boolean; item: Item; jol: Jol | null }>;
  dismissNextSession(taskId: string): Promise<void>;

  // course
  getCourseMap(): Promise<CourseMapView>;
  addToPlaylist(videoId: string): Promise<void>;

  // player
  getVariant(videoId: string): Promise<VariantView>;
  postCheckpointAnswer(a: CheckpointAnswerInput): Promise<{ correct: boolean; queuedForTomorrow: boolean; responseId: string }>;
  skipCheckpoint(videoId: string): Promise<void>;
  markWatched(videoId: string): Promise<void>;
  /** How far into the video the student has got; drives "pick up where you left off" (D13). */
  recordProgress(videoId: string, t: number, durationS: number): Promise<void>;
  postJol(videoId: string, jol: Jol): Promise<void>;
  postSelfExplanation(videoId: string, mode: "frame" | "free", blanks: string[], text: string): Promise<void>;
  postDifficulty(videoId: string, d: Difficulty): Promise<void>;
  listNotes(videoId: string): Promise<{ id: string; video_t: number; text: string }[]>;
  addNote(videoId: string, videoT: number, text: string): Promise<void>;
  updateNote(noteId: string, text: string): Promise<void>;
  deleteNote(noteId: string): Promise<void>;
  postClaimVerdict(videoId: string, claimIdx: number, verdict: "matches" | "mismatch", note: string): Promise<void>;
  postReport(videoId: string, category: ReportCategory, videoT: number, note: string): Promise<void>;
  /** A report about a video, a question or the app; throws on an unknown video or question or a bad category. */
  reportProblem(report: ProblemReportInput): Promise<{ id: string }>;
  getReportTargets(): Promise<ReportTargetsView>;

  // study questionnaires (plan/study-instruments-plan.md): research participants only
  /** batteries due and not yet submitted, minus any put off with "Not now" this visit */
  getStudyTasks(): Promise<StudyTaskView[]>;
  getBattery(id: string): Promise<BatteryView>;
  /** merges answers (null = skipped on purpose) */
  saveBatteryAnswers(id: string, answers: BatteryRecord["answers"]): Promise<void>;
  /** items never answered are recorded as skipped */
  submitBattery(id: string): Promise<void>;
  snoozeBattery(id: string): Promise<void>;
  /** the researcher export (I12) */
  exportStudyCsv(): Promise<string>;

  // data rights
  /**
   * Everything recorded about the student. The top level is the course they are in now (levels, answers, notes) with what is
   * theirs across courses (events, settings, questionnaires, consent). With a backend it also has `courses`: each of their
   * courses' levels, answers, notes and sittings, the one they are in included.
   */
  exportMyData(): Promise<Record<string, unknown>>;
  resetModel(): Promise<void>;
}

// ---------------------------------------------------------------- uploads (plan/slide-uploads-plan.md)

/** A lecture of an uploaded course and how far its slides are (U14). */
/** A lecture of an uploaded course and its slides (plan/slide-uploads-plan.md V1-V3): one per automatically organized deck. */
export interface LectureStateView {
  n: number;
  /** sorts the lectures in teaching order, and an upload's `suggested_position` among them (not a lecture number) */
  position: number;
  title: string;
  state: "analyzing" | "ready" | "failed";
  decks: { id: string; file_name: string; status: "unplaced" | "queued" | "processing" | "ready" | "failed" }[];
}

/** GET /api/courses/mine: no course yet, the syllabus being read (or failed), or the course. */
export type MyCourseView =
  | { status: "none" }
  | { status: "reading" }
  | { status: "failed"; error: string | null }
  | {
      status: "ready";
      course: {
        id: string;
        code: string;
        name: string;
        /** in teaching order */
        lectures: LectureStateView[];
        /** videos for this course that are still being made (a student's check set their level, the worker has not finished), so the phone keeps looking */
        videos_pending: number;
        /** Slide files still being read or organized before their lectures exist. */
        slides_pending?: number;
      };
      /** a syllabus for another course, from a student who is in one: being read, or failed until they have seen why */
      adding: { status: "reading" } | { status: "failed"; error: string } | null;
    };

/** One of the student's courses (GET /api/courses): Home and the courses drawer. */
export interface CourseListItem {
  id: string;
  code: string;
  name: string;
  /** the course they are in now: the one every other call is about */
  active: boolean;
  /** placed in the course so far, and those with their slides read */
  lectures: number;
  lectures_ready: number;
  /** 0..1: KUs watched over KUs in the course */
  progress: number;
}

/** GET /api/courses/:id/files: the files this student uploaded to the course, for "Syllabus & Course Slides". */
export interface CourseFilesView {
  syllabus: { id: string; file_name: string; uploaded_at: number } | null;
  /** in teaching order of the lecture each became, then the files not (yet) a lecture, oldest first */
  slides: {
    id: string;
    file_name: string;
    uploaded_at: number;
    /**
     * lecture: these slides are that lecture; same_as: a copy of slides the course already has (that lecture);
     * updated_version: a newer version of that lecture's slides, logged but not used; to_review: waiting for the
     * server to organize it automatically (legacy state name); reading: still being read; failed: could not be read or processed
     */
    state: "lecture" | "same_as" | "updated_version" | "to_review" | "reading" | "failed";
    lecture: { n: number; title: string } | null;
  }[];
}

/** Real uploaded documents shown in the analyzer. Page previews are separate from document-level AI processing. */
export interface AnalyzerMaterial {
  id: string;
  file_name: string;
  kind: "syllabus" | "slides";
  state: "queued" | "reading" | "organizing" | "analyzing" | "ready" | "failed";
  preview_state: "preparing" | "ready" | "failed";
  unit: "page" | "slide" | "section";
  pages: { n: number; text: string; image_url: string | null }[];
}

/** One row of the review screen (V1). */
export interface UploadView {
  id: string;
  file_name: string;
  status: "reading" | "read" | "confirmed" | "failed";
  outcome: "new" | "existing" | "updated_version" | "over_cap" | "unreadable" | null;
  error: string | null;
  deck: { id: string; page_count: number; status: LectureStateView["decks"][number]["status"] } | null;
  /** what the slides teach, as the reader said (or the lecture's title once placed) */
  title: string | null;
  summary: string | null;
  /** the lecture these slides already are (someone placed them, or this is an updated version of them) */
  placed_lecture_n: number | null;
  /** the reader or the placement call is still working, so there is no suggestion yet */
  placing: boolean;
  /** where the placement call put it among the lectures (compare with their positions); null until it has */
  suggested_position: number | null;
  /** false: a guess the student should check */
  suggestion_sure: boolean;
  /** the deck is not placed yet, so this student places and names it */
  can_place: boolean;
}

/**
 * The review screen's "Confirm all" (V1): the course's lectures and this student's new decks in teaching order. The
 * lectures must stay in their order (only new decks move); a new deck may be renamed.
 */
export type UploadOrderEntry = { lecture_n: number } | { upload_id: string; title?: string };

/** A file picked on the phone (expo-document-picker's asset) or in a browser (with its `file`). */
export interface UploadFile {
  name: string;
  uri: string;
  mimeType?: string | null;
  file?: Blob | null;
}

