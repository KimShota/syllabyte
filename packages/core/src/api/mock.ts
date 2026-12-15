import { learningApi, validateLearningContext } from "./learning";
import { misconceptionApi, misconceptionClips, requestMisconceptionClip, wantsMisconceptionClip } from "./misconception";
import { REPORT_CATEGORIES, REPORT_NOTE_MAX, REPORT_TARGETS, reportNeedsNote } from "../content/reports";
import { track } from "../events";
import { fixtures, itemById, lectureByN, slideText, slideUrl, topicById, videoById } from "../fixtures";
import { nextAssessmentStep, prelecturePlan, questionNeeds, week0Lectures, week0Plan, type AssessmentPlan } from "../logic/assessment";
import { calibrationBlock1, calibrationBlock2 } from "../logic/calibration";
import { droppedEarly } from "../logic/engagement";
import { kuLevels, levelUpdates } from "../logic/kuProfile";
import { studyCsv } from "../logic/instruments";
import { lecturesInOrder } from "../logic/lectures";
import { overallLevel } from "../logic/levels";
import { sittingReview } from "../logic/sittingReview";
import { createTask, currentNextSession } from "../logic/nextSession";
import {
  buildPlaylistState,
  displayOrder,
  servedLevel,
  upcomingLecture,
  whyOrder,
  type BuildInput,
} from "../logic/playlist";
import { changesCount, tailoringRows } from "../logic/receipt";
import { weekOf } from "../logic/time";
import { advanceLectures, currentLecture, lectureGate, nextLecture, openByResearcher, openLectures, type LectureGate, type UnlockInput } from "../logic/unlock";
import { kuEmphasis, kuTone, lastEmphasis, studentTone } from "../logic/videoRequests";
import { getState, isOnboarded, mutate, now } from "../store";
import { EMPHASES, TONES } from "../types";
import type {
  Choice, ClaimView, Item, ItemTier, KuLevel, KuLevelRow, Level, LectureLevels, LectureProgressRecord, PlaylistEntry, PrecheckView, QuestionNeed, QuestionsReady,
  ReportRecord, ResponseRecord, ReviewStatus, SittingState, Video, VideoCardView, VariantView,
} from "../types";
import { uid } from "../util";
import type { Api, ProblemReportInput } from "./types";

// ----------------------------------------------------------------- helpers

const clone = <T,>(x: T): T => JSON.parse(JSON.stringify(x)) as T;
const S = () => getState();
const cfg = () => fixtures().course.config;
const week = () => weekOf(now(), S().semester_start);
const topicTitle = (id: string) => topicById(id).title;
const lectureTitle = (n: number) => lectureByN(n).title;
const profileInput = () => ({ course: fixtures().course, items: fixtures().items, responses: S().responses });
/** The lecture whose videos are next: the schedule's, unless the demo moved it. */
const upcoming = () =>
  S().upcoming_lecture ?? (unlockOn() ? currentLecture(fixtures().course, lectureProgress(), S().sittings) : upcomingLecture(fixtures().course, week()));
/** Lectures open as the student completes them (logic/unlock.ts), unless one is pinned. */
const unlockOn = () => cfg().unlock_by_completion === true && !cfg().upcoming_lecture_override && S().upcoming_lecture === null;
const lectureProgress = () => S().lecture_progress ?? {};
const openNow = () => openLectures(fixtures().course, lectureProgress(), S().sittings);
/** A lecture's check the student can't take yet: an earlier lecture isn't complete. */
const checkLocked = (id: string) => unlockOn() && sittingKind(id) === "lecture" && !openNow().has(sittingLecture(id)!);
/** Done, or there is none: uploaded courses start with lecture 1's check (plan/slide-uploads-plan.md V6). */
const baselineDone = () => isOnboarded(S()) || cfg().cat_week0_lectures === 0;
const research = () => S().consent === "research";

/**
 * No study questionnaire is asked (2026-12-07): the module questionnaires were dropped, then the baseline ("About you")
 * too. One opened before then is neither offered nor answerable; its answers are kept, exported and deleted on request.
 */
function notAsked(id: string): never {
  if (!research()) throw new Error("study questionnaires are for research participants only");
  throw new Error(`questionnaire ${id} is not due`);
}

function addResponse(
  item: Item,
  choice: Choice,
  o: { confidence?: ResponseRecord["confidence"]; hintUsed?: boolean; latencyMs?: number; replace?: boolean } = {},
): ResponseRecord {
  const correct = choice === "not_sure" ? null : choice === item.correct_index;
  const r: ResponseRecord = {
    id: uid("r"),
    item_id: item.id,
    topic_id: item.topic_id,
    video_id: item.context === "assessment" ? null : item.ku_id,
    context: item.context,
    choice,
    correct,
    confidence: o.confidence ?? null,
    hint_used: o.hintUsed ?? false,
    latency_ms: o.latencyMs ?? 0,
    at: now(),
  };
  mutate((s) => {
    if (o.replace) s.responses = s.responses.filter((x) => !(x.item_id === item.id && x.context === item.context));
    s.responses.push(r);
  });
  return r;
}

function effectiveReview(videoId: string): ReviewStatus {
  const s = S();
  const base = s.review[videoId] ?? videoById(videoId).review_status;
  if (base === "hidden" || base === "approved") return base;
  const mismatch = Object.values(s.claims).some((c) => c.video_id === videoId && c.verdict === "mismatch");
  const open = s.reports.some((r) => r.video_id === videoId && r.status === "open");
  return mismatch || open ? "flagged" : base;
}

/** The longest question stem a report keeps as its `about`. */
const REPORT_ABOUT_MAX = 800;

/** How many answered questions the report form offers. */
const REPORT_QUESTIONS_SHOWN = 30;

function findItem(id: string): Item | null {
  try {
    return itemById(id);
  } catch {
    return null;
  }
}

/**
 * A report as it is stored, from what a student sent. The server runs this for any request, so nothing is trusted:
 * the video or question must be in the student's course, the category one the form offers, the note a bounded string.
 */
function checkReport(input: ProblemReportInput): Omit<ReportRecord, "id" | "status" | "at"> {
  if (!input || typeof input !== "object") throw new Error("a report is required");
  const target = input.target;
  if (!REPORT_TARGETS.some((t) => t.id === target)) throw new Error("unknown report target");
  if (!REPORT_CATEGORIES[target].some((c) => c.id === input.category)) throw new Error("unknown report category");
  if (typeof input.note !== "string") throw new Error("note must be text");
  const note = input.note.trim().slice(0, REPORT_NOTE_MAX);
  if (!note && reportNeedsNote(target, input.category)) throw new Error("say what happened");
  if (input.target === "video") {
    const video = videoById(String(input.video_id));
    const t = input.video_t;
    if (t !== null && !(typeof t === "number" && Number.isFinite(t) && t >= 0)) throw new Error("video_t must be a time in seconds");
    return {
      target, video_id: video.id, category: input.category, video_t: t === null ? null : Math.min(Math.round(t), Math.ceil(video.duration_s)), note,
      about: video.title, lecture_n: video.lecture_n,
    };
  }
  if (input.target === "question") {
    const item = itemById(String(input.item_id));
    let lecture: number | null = null;
    try {
      lecture = topicById(item.topic_id).first_lecture;
    } catch {
      // a question outside the course's lectures (none today): no lecture
    }
    return { target, video_id: "", item_id: item.id, category: input.category, video_t: null, note, about: item.stem.slice(0, REPORT_ABOUT_MAX), lecture_n: lecture };
  }
  const screen = typeof input.screen === "string" ? input.screen.slice(0, 200) : undefined;
  return { target, video_id: "", category: input.category, video_t: null, note, ...(screen ? { screen } : {}) };
}

function reviewMap(): Record<string, ReviewStatus> {
  return Object.fromEntries(fixtures().videos.map((v) => [v.id, effectiveReview(v.id)]));
}

function buildInput(prev: PlaylistEntry[]): BuildInput {
  const s = S();
  return {
    course: fixtures().course, videos: fixtures().videos, items: fixtures().items, levels: s.levels, responses: s.responses, watched: s.watched,
    progress: s.progress, review: reviewMap(), prev, known: s.known_videos, added: s.added_videos, week: week(), now: now(),
    upcoming: s.upcoming_lecture ?? undefined,
  };
}

const levelOf = (kuId: string): Level => S().levels[kuId]?.level ?? 2;

/** A video is made once, at the KU's level when it is first needed, and never remade (plan D15). */
function ensureMade(kuId: string): void {
  mutate((s) => {
    if (s.made[kuId] === undefined) pinMade(s, kuId);
  });
}

/**
 * Pins a KU's video to the level, emphasis (plan/explanation-emphasis-plan.md D5) and tone (plan/dialogue-tone-plan.md)
 * it is made at. A default (balanced, casual) is kept as no entry, so an entry left from before a restart goes.
 */
function pinMade(s: ReturnType<typeof S>, kuId: string): void {
  s.made[kuId] = (s.levels[kuId]?.level ?? 2) as Level;
  const emphasis = kuEmphasis(fixtures().course, s.sittings, kuId);
  const { [kuId]: _e, ...otherEmphases } = s.made_emphasis ?? {};
  s.made_emphasis = emphasis !== "balanced" ? { ...otherEmphases, [kuId]: emphasis } : otherEmphases;
  const tone = kuTone(fixtures().course, s.sittings, kuId, studentTone(s.settings));
  const { [kuId]: _t, ...otherTones } = s.made_tone ?? {};
  s.made_tone = tone !== "casual" ? { ...otherTones, [kuId]: tone } : otherTones;
}

/** A sitting's tone is the setting at its first answer (or its end), kept through later changes (plan/dialogue-tone-plan.md). */
function fixTone(s: ReturnType<typeof S>, id: string): void {
  s.sittings[id].tone ??= studentTone(s.settings);
}

function rebuildPlaylist(keepManual = false): void {
  mutate((s) => {
    const next = buildPlaylistState(buildInput(s.playlist.entries));
    next.manual_order = keepManual ? s.playlist.manual_order : null;
    s.playlist = next;
    for (const e of next.entries) {
      const ku = videoById(e.video_id).ku_id;
      if (s.made[ku] === undefined) pinMade(s, ku);
    }
  });
}

/**
 * With the server, videos are made on demand, so one can arrive after the student's playlist was last built (it is
 * saved state, rebuilt at a sitting, a missed question and the like). Rebuilds it when it can now list a video it does
 * not, and only then, so the order a student has seen doesn't move. Not an Api call: the server runs it before each of
 * a student's requests (apps/server/src/runner.ts). The demo course has all its videos from the start.
 */
export function syncPlaylistWithVideos(): void {
  if (!baselineDone()) return;
  const listed = new Set(S().playlist.entries.map((e) => e.video_id));
  const next = buildPlaylistState(buildInput(S().playlist.entries));
  if (next.entries.some((e) => !listed.has(e.video_id))) rebuildPlaylist(true);
}

function card(video: Video, entry: PlaylistEntry | null): VideoCardView {
  const level = levelOf(video.ku_id);
  const made = S().made[video.ku_id] ?? null;
  const served = servedLevel(made ?? level, [video.file_level]);
  return {
    entry_id: entry?.id ?? null,
    video_id: video.id,
    title: video.short_title,
    lecture_n: video.lecture_n,
    duration_s: video.duration_s,
    poster_url: video.poster_url,
    tag: entry?.tag ?? null,
    state: entry?.state ?? (S().watched[video.id] ? "watched" : "todo"),
    ku_id: video.ku_id,
    topic_id: video.topic_id,
    topic_title: topicTitle(video.topic_id),
    level,
    made_level: made,
    served_level: served.level,
    fallback_note: served.note,
    review_status: effectiveReview(video.id),
    skip_reason: entry?.skip_reason ?? null,
  };
}

function overall(): Level | null {
  const ls = Object.values(S().levels).filter((l) => !l.not_checked).map((l) => l.level);
  return ls.length ? overallLevel(ls) : null;
}

function entryFor(entryId: string): PlaylistEntry {
  const e = S().playlist.entries.find((x) => x.id === entryId);
  if (!e) throw new Error(`unknown playlist entry ${entryId}`);
  return e;
}

// ---- levels: the published level of every KU (plan D6, D11)

function kuRows(lectureN: number): KuLevelRow[] {
  const s = S();
  return fixtures().course.kus
    .filter((k) => k.lecture_n === lectureN && s.levels[k.id])
    .map((ku) => ({ ku, level: s.levels[ku.id], made_level: s.made[ku.id] ?? null }));
}

function lectureLevels(): LectureLevels[] {
  return fixtures().course.lectures.map((lecture) => ({ lecture, rows: kuRows(lecture.n) })).filter((l) => l.rows.length > 0);
}

/**
 * Publish the levels the answers so far support, for the selected KUs (all by default). Uploaded prechecks publish
 * each KU after its answer; the final publication leaves those settled levels fixed so queued videos stay valid.
 * A level the student set is not overwritten; only its suggestion moves.
 * Returns what changed for KUs the model owns.
 */
function publishLevels(cause: "baseline" | "lecture_check", selected?: Set<string>): ReturnType<typeof levelUpdates> {
  const est = Object.fromEntries(Object.entries(kuLevels(profileInput())).filter(([id]) => !selected || selected.has(id)));
  const before = Object.fromEntries(Object.values(S().levels).filter((l) => l.source === "model").map((l) => [l.ku_id, l.level]));
  mutate((s) => {
    for (const ku of fixtures().course.kus) {
      const e = est[ku.id];
      if (!e) continue;
      const cur = s.levels[ku.id];
      if (!cur) {
        s.levels[ku.id] = {
          ku_id: ku.id, level: e.level, source: "model", suggested_level: e.level, reason: e.reason, not_checked: e.not_checked,
          provisional: e.provisional, history: [{ level: e.level, source: "model", at: now(), cause }],
        };
        continue;
      }
      cur.suggested_level = e.level;
      cur.reason = e.reason;
      cur.not_checked = e.not_checked && cur.source === "model";
      cur.provisional = e.provisional;
      if (cur.source === "model" && cur.level !== e.level) {
        cur.level = e.level;
        cur.history.push({ level: e.level, source: "model", at: now(), cause });
      }
    }
  });
  return levelUpdates(before, est, fixtures().course.kus, new Map(fixtures().course.lectures.map((l) => [l.n, l.title])));
}

/**
 * KUs from slides processed after the student's levels were published (U10) get a level at once: their lecture's
 * estimate when the student has answered on that lecture, else the provisional one. Nothing else moves, and no
 * "What changed" card is shown: nothing changed for the student.
 */
function levelNewKus(): void {
  if (!Object.keys(S().levels).length) return;
  const fresh = fixtures().course.kus.filter((k) => !S().levels[k.id]);
  if (!fresh.length) return;
  const est = kuLevels(profileInput());
  mutate((s) => {
    for (const ku of fresh) {
      const e = est[ku.id];
      s.levels[ku.id] = {
        ku_id: ku.id, level: e.level, source: "model", suggested_level: e.level, reason: e.reason, not_checked: e.not_checked,
        provisional: e.provisional, history: [{ level: e.level, source: "model", at: now(), cause: "slides_added" }],
      };
    }
  });
}

function describeLevelChange(ku: string, from: Level, to: Level, cause: string, at: number): string {
  const wk = weekOf(at, S().semester_start);
  const lecture = lectureTitle(fixtures().course.kus.find((k) => k.short_title === ku)?.lecture_n ?? 1);
  const when =
    cause === "lecture_check" ? `at your “${lecture}” check` : cause === "use_suggested" ? `in Week ${wk}, when you went back to our level` : `in Week ${wk}, when you changed it`;
  return `“${ku}” went from Level ${from} to Level ${to} ${when}.`;
}

// ---- adaptive sittings (plan D8, D9)

const sittingKind = (id: string): SittingState["kind"] => (id === "week0" ? "week0" : "lecture");
const sittingLecture = (id: string): number | null => (id === "week0" ? null : Number(id.split("-")[1]));
/** The baseline covers the lectures fixed at its first answer, or those that have bank items now (U9). */
const baselineLectures = (): number[] => S().sittings.week0?.lectures ?? week0Lectures(fixtures().course, fixtures().items);
const planOf = (id: string): AssessmentPlan =>
  id === "week0" ? week0Plan(fixtures().course, fixtures().items, baselineLectures()) : prelecturePlan(fixtures().course, sittingLecture(id)!);
/** Whether students may pick how videos explain things (CourseConfig.explanation_emphasis; on unless set to false). */
const emphasisOn = () => cfg().explanation_emphasis !== false;
/** A sitting's emphasis fields for its view (plan/explanation-emphasis-plan.md D2-D3). */
function emphasisOf(id: string) {
  const st = S().sittings[id];
  return {
    emphasis: st?.emphasis ?? null,
    // switched off: no picker; a choice already made stays on the sitting and is still what its videos follow
    emphasis_open: emphasisOn() && (!st || (!st.answered_ids.length && !st.finished_at && !st.skipped)),
    last_emphasis: lastEmphasis(S().sittings),
  };
}
const sittingLabel = (id: string) => (id === "week0" ? "Start check" : `${lectureTitle(sittingLecture(id)!)} check`);

function ensureSitting(id: string): void {
  mutate((s) => {
    if (!s.sittings[id]) {
      s.sittings[id] = {
        id, kind: sittingKind(id), lecture_n: sittingLecture(id), answered_ids: [], started_at: now(), finished_at: null, skipped: false, week: null,
        lectures: id === "week0" ? week0Lectures(fixtures().course, fixtures().items) : null,
      };
    }
  });
}

function currentOf(id: string) {
  const st = S().sittings[id];
  if (st?.finished_at) return null;
  return nextAssessmentStep(planOf(id), st?.answered_ids.length ?? 0, { ...profileInput(), settled_ku_ids: st?.settled_ku_ids });
}

const failed = (need: QuestionNeed) => (fixtures().question_failures ?? []).some((f) => f.ku_id === need.ku_id && f.tier === need.tier);

const BANK_TIERS: readonly ItemTier[] = ["basic", "applied", "advanced"];

/**
 * An uploaded lecture's check, before its first answer: how many of the lecture's topics have their questions written
 * (each of the three tiers saved, or given up after its bank's rewrites), or null when all have and the check can open.
 * Every question is written before the check starts, so the student never waits between questions.
 */
function questionsReady(id: string): QuestionsReady | null {
  if (!cfg().questions_on_demand || sittingKind(id) !== "lecture") return null;
  if ((S().sittings[id]?.answered_ids.length ?? 0) > 0) return null;
  const n = sittingLecture(id);
  const kus = fixtures().course.kus.filter((k) => k.lecture_n === n);
  // a tier is settled when its question is saved or it was given up (a whole bank that failed gives up all three)
  const gaveUp = new Set((fixtures().question_failures ?? []).map((f) => `${f.ku_id}|${f.tier}`));
  const items = fixtures().items;
  const settled = (kuId: string) => BANK_TIERS.every((t) =>
    gaveUp.has(`${kuId}|${t}`) || items.some((i) => i.context === "assessment" && i.ku_id === kuId && i.tier === t));
  const ready = kus.filter((k) => settled(k.id)).length;
  return ready < kus.length ? { ready, total: kus.length } : null;
}

/**
 * The questions to write now for this student (V4): for the check that is due and any check they are in the middle
 * of, the one it waits for and nothing ahead of it. The server queues them after each of the student's requests.
 */
export function questionNeedsNow(openedSitting?: string): QuestionNeed[] {
  if (!cfg().questions_on_demand) return [];
  const ids = new Set(Object.values(S().sittings).filter((st) => !st.finished_at && !st.skipped).map((st) => st.id));
  if (openedSitting) ids.add(openedSitting);
  const due = precheck();
  if (due) ids.add(due.sitting_id);
  const out: QuestionNeed[] = [];
  for (const id of ids) {
    const st = S().sittings[id];
    for (const need of questionNeeds(planOf(id), st?.answered_ids.length ?? 0, { ...profileInput(), settled_ku_ids: st?.settled_ku_ids })) {
      if (!out.some((o) => o.ku_id === need.ku_id && o.tier === need.tier)) out.push(need);
    }
  }
  return out;
}

/**
 * The next lecture, whose questions are written while the student is still on this one, so its check is ready when it
 * opens. Only once this lecture's own videos are made: until then the worker has those to do.
 */
function lectureToPrepare(): number | null {
  if (!unlockOn()) return null;
  const n = upcoming();
  if (!openNow().has(n)) return null;
  const gate = lectureGate(unlockInput(), n);
  return gate.check_done && !gate.being_made.length ? nextLecture(fixtures().course, openNow()) : null;
}

/** Lectures whose checks are due or open: warm their tier banks before an answer needs the next question. */
export function questionBankLectures(openedSitting?: string): number[] {
  if (!cfg().questions_on_demand) return [];
  const ids = new Set(Object.values(S().sittings).filter((st) => !st.finished_at && !st.skipped).map((st) => st.id));
  if (openedSitting) ids.add(openedSitting);
  const due = precheck();
  if (due) ids.add(due.sitting_id);
  const ahead = lectureToPrepare();
  if (ahead !== null) ids.add(`lecture-${ahead}`);
  return [...new Set([...ids].flatMap((id) => planOf(id).slots.flatMap((slot) => slot.role === "new" && slot.lecture_n !== null ? [slot.lecture_n] : [])))];
}

function unlockInput(): UnlockInput {
  const s = S();
  return {
    course: fixtures().course, videos: fixtures().videos, sittings: s.sittings, watched: s.watched, responses: s.responses, progress: lectureProgress(),
    failedKus: new Set(fixtures().video_failures ?? []), hidden: (id) => effectiveReview(id) === "hidden",
  };
}

/** How long after its last answer a check the app never closed (it was killed on the last question) is closed here. */
const CLOSE_CHECK_AFTER_MS = 2 * 60 * 1000;

/**
 * Records the lectures the student completed and opens the next one (logic/unlock.ts). Not an Api call: the server runs
 * it before each of a student's requests (apps/server/src/runner.ts), so a video that finishes or fails between two
 * requests counts at the next one.
 */
export function syncLectureUnlocks(): void {
  if (!unlockOn()) return;
  for (const st of Object.values(S().sittings)) {
    if (st.kind !== "lecture" || st.finished_at || !st.answered_ids.length || currentOf(st.id)) continue;
    const last = Math.max(...S().responses.filter((r) => st.answered_ids.includes(r.item_id)).map((r) => r.at));
    if (now() - last >= CLOSE_CHECK_AFTER_MS) void mockApi.finishSitting(st.id); // runs to its end at once
  }
  const add = advanceLectures(unlockInput(), now());
  if (!Object.keys(add).length) return;
  mutate((s) => {
    s.lecture_progress = { ...(s.lecture_progress ?? {}), ...add };
  });
}

export interface LectureStanding extends LectureGate {
  lecture_n: number;
  title: string;
  open: boolean;
  record: LectureProgressRecord | null;
}

/** Where the student stands in each lecture, for a researcher helping one who is stuck. Not an Api call. */
export function lectureStandings(): LectureStanding[] {
  const open = openNow();
  return lecturesInOrder(fixtures().course).map((l) => ({
    lecture_n: l.n, title: l.title, open: open.has(l.n), record: lectureProgress()[l.n] ?? null, ...lectureGate(unlockInput(), l.n),
  }));
}

/** A researcher opens a lecture (the next one by default) for this student. Not an Api call: students can't reach it. */
export function unlockLectureAsResearcher(reason: string, n?: number): number {
  if (!unlockOn()) throw new Error("lectures do not open by completion in this course");
  const target = n ?? nextLecture(fixtures().course, openNow());
  if (target === null) throw new Error("there is no later lecture to open");
  const add = openByResearcher(unlockInput(), target, reason, now());
  mutate((s) => {
    s.lecture_progress = { ...(s.lecture_progress ?? {}), ...add };
  });
  return target;
}

/** The check before the upcoming lecture's videos, when one is due. */
function precheck(): PrecheckView | null {
  const s = S();
  if (!baselineDone()) return null;
  const n = upcoming();
  if (!fixtures().course.lectures.some((l) => l.n === n)) return null;
  const id = `lecture-${n}`;
  const st = s.sittings[id];
  if (checkLocked(id) || !fixtures().course.kus.some((k) => k.lecture_n === n)) return null;
  // where completion opens lectures a check can't be passed over: the next lecture would never open
  if (st?.finished_at || (st?.skipped && !unlockOn())) return null;
  // a researcher opened a later lecture: this one's check is no longer asked for
  if (unlockOn() && lectureProgress()[n]?.completed_at) return null;
  // the baseline just covered this lecture, in this lecture week: no second check yet
  const w0 = s.sittings.week0;
  if (w0?.finished_at && w0.week === week() && baselineLectures().includes(n)) return null;
  const gate = questionsReady(id);
  if (!gate && !currentOf(id)) return null;
  return { sitting_id: id, lecture_n: n, title: lectureTitle(n), total: planOf(id).slots.length, answered: st?.answered_ids.length ?? 0, questions_ready: gate };
}

// --------------------------------------------------------------------- api

export const mockApi: Api = {
  ...learningApi((videoId) => mockApi.markWatched(videoId)),
  ...misconceptionApi,
  async getMe() {
    levelNewKus();
    const s = S();
    return {
      course: fixtures().course, participant_code: s.participant_code, consent: s.consent, condition: s.condition, week: week(),
      now: now(), settings: s.settings, onboarding_done: baselineDone(),
      baseline_available: cfg().cat_week0_lectures > 0 && (isOnboarded(s) || planOf("week0").slots.length > 0),
    };
  },

  async postConsent(research) {
    // The condition is the researcher's (plan I11), so consent leaves it alone.
    mutate((s) => {
      s.consent = research ? "research" : "no_research";
    });
    track("consent_given", { type: "consent" }, { research });
  },

  async withdrawFromResearch(deletePast) {
    mutate((s) => {
      s.consent = "no_research";
      if (deletePast) {
        s.events = [];
        s.study = {};
      }
    });
  },

  async updateSettings(patch) {
    const before = S().settings;
    if (patch.dialogue_tone !== undefined) {
      if (!TONES.includes(patch.dialogue_tone)) throw new Error(`unknown tone "${patch.dialogue_tone}"`);
      if (cfg().dialogue_tone === false) throw new Error("choosing how the characters talk is switched off");
    }
    mutate((s) => {
      s.settings = { ...s.settings, ...patch };
    });
    if (patch.captions !== undefined && patch.captions !== before.captions) track("captions_toggled", { type: "setting" }, { on: patch.captions, from: "settings" });
    if (patch.dialogue_tone !== undefined && patch.dialogue_tone !== studentTone(before))
      track("tone_chosen", { type: "setting" }, { tone: patch.dialogue_tone, from: studentTone(before) });
  },

  // ---- adaptive sittings
  async getSitting(id) {
    const plan = planOf(id);
    const st = S().sittings[id];
    // a lecture that isn't open yet shows no question, like one whose questions are still being written
    const gate = questionsReady(id) ?? (checkLocked(id) ? { ready: 0, total: plan.slots.length } : null);
    if (gate) {
      return {
        id, kind: sittingKind(id), lecture_n: sittingLecture(id), label: sittingLabel(id), total: plan.slots.length,
        answered: 0, done: false, current: null, preparing: "writing", waiting_for: null, questions_ready: gate, ...emphasisOf(id),
      };
    }
    const next = currentOf(id);
    return {
      ...emphasisOf(id),
      id, kind: sittingKind(id), lecture_n: sittingLecture(id), label: sittingLabel(id), total: plan.slots.length,
      answered: st?.answered_ids.length ?? 0, done: Boolean(st?.finished_at) || next === null,
      current: next?.item ? { item: next.item, lecture_n: next.lecture_n, lecture_title: lectureTitle(next.lecture_n), role: next.role } : null,
      preparing: next?.need ? (failed(next.need) ? "failed" : "writing") : null,
      waiting_for: next?.need ?? null,
      questions_ready: null,
    };
  },

  async answerSitting(id, itemId, choice, latencyMs) {
    if (checkLocked(id)) throw new Error(`sitting ${id} opens once the lecture before it is complete`);
    if (questionsReady(id)) throw new Error(`sitting ${id} opens once its questions are written`);
    const next = currentOf(id);
    if (!next?.item || next.item.id !== itemId) throw new Error(`"${itemId}" is not the question sitting ${id} is on`);
    ensureSitting(id);
    const item = itemById(itemId);
    addResponse(item, choice, { latencyMs });
    mutate((s) => {
      s.sittings[id].answered_ids.push(itemId);
      fixTone(s, id);
    });
    if (cfg().questions_on_demand && S().sittings[id].kind === "lecture" && next.role === "new" && item.ku_id) {
      const kuId = item.ku_id;
      const updates = publishLevels("lecture_check", new Set([kuId]));
      mutate((s) => {
        const st = s.sittings[id];
        st.settled_ku_ids = [...(st.settled_ku_ids ?? []), kuId];
        st.level_updates = [...(st.level_updates ?? []), ...updates];
      });
    }
    track("cat_answered", { type: "item", id: itemId }, {
      sitting: id, lecture: next.lecture_n, role: next.role, tier: item.tier, choice, correct: choice === "not_sure" ? null : choice === item.correct_index,
    });
  },

  async finishSitting(id) {
    const st = S().sittings[id];
    if (!st || st.finished_at) return;
    mutate((s) => {
      s.sittings[id].finished_at = now();
      s.sittings[id].week = week();
      fixTone(s, id);
    });
    if (st.kind === "week0") {
      publishLevels("baseline");
      rebuildPlaylist();
      for (const ku of fixtures().course.kus) track("level_suggested", { type: "ku", id: ku.id }, { level: S().levels[ku.id].level });
    } else {
      const settled = new Set(st.settled_ku_ids ?? []);
      const remaining = new Set(fixtures().course.kus.filter((k) => !settled.has(k.id)).map((k) => k.id));
      const updates = [...(st.level_updates ?? []), ...publishLevels("lecture_check", remaining)];
      if (updates.length) {
        mutate((s) => {
          s.level_updates.push({ id: uid("lu"), lecture_n: st.lecture_n!, at: now(), updates, seen: false });
        });
      }
      rebuildPlaylist();
      track("levels_updated", { type: "lecture", id: String(st.lecture_n) }, { up: updates.filter((u) => u.direction === "up").length, down: updates.filter((u) => u.direction === "down").length });
    }
    track("cat_finished", { type: "sitting", id }, { answered: S().sittings[id].answered_ids.length });
  },

  async setSittingEmphasis(id, emphasis) {
    if (!EMPHASES.includes(emphasis)) throw new Error(`unknown emphasis "${emphasis}"`);
    if (!emphasisOn()) throw new Error("choosing how videos explain things is switched off");
    const st = S().sittings[id];
    if (st && (st.answered_ids.length || st.finished_at || st.skipped)) throw new Error(`sitting ${id} has started: its emphasis is fixed`);
    if (checkLocked(id)) throw new Error(`sitting ${id} opens once the lecture before it is complete`);
    const last = lastEmphasis(S().sittings);
    ensureSitting(id);
    mutate((s) => {
      s.sittings[id].emphasis = emphasis;
    });
    track("emphasis_chosen", { type: "sitting", id }, { lecture: sittingLecture(id), emphasis, same_as_last: last === emphasis, first: last === null });
  },

  async getSittingReview(id) {
    const st = S().sittings[id];
    if (!st || st.kind !== "lecture" || !st.finished_at || st.skipped) return null;
    return sittingReview(st, S().responses, itemById, fixtures().course.kus, (t) => topicById(t).title);
  },

  async skipSitting(id) {
    ensureSitting(id);
    mutate((s) => {
      s.sittings[id].skipped = true;
    });
  },

  async pickAllLevels(level, fromQuestion) {
    const est = kuLevels(profileInput());
    ensureSitting("week0");
    mutate((s) => {
      for (const ku of fixtures().course.kus) {
        s.levels[ku.id] = {
          ku_id: ku.id, level, source: "student", suggested_level: est[ku.id].level, reason: est[ku.id].reason, not_checked: false,
          provisional: false, history: [{ level, source: "student", at: now(), cause: "pick_all" }],
        };
      }
      s.picked_own = true;
      s.sittings.week0.finished_at = now();
      s.sittings.week0.week = week();
      fixTone(s, "week0");
    });
    rebuildPlaylist();
    track("level_corrected", { type: "all_kus" }, { to: level, source_screen: "onboarding_pick_own", at_question: fromQuestion });
  },

  async getStartResult() {
    const s = S();
    const checked = Object.values(s.levels).filter((l) => !l.not_checked).map((l) => l.level);
    const answered = s.sittings.week0?.answered_ids ?? [];
    return {
      overall_level: overallLevel(checked),
      lectures: lectureLevels(),
      review: answered.map((id) => {
        const r = [...s.responses].reverse().find((x) => x.item_id === id);
        return { item: itemById(id), choice: r?.choice };
      }),
    };
  },

  async keepLevels() {
    track("level_kept", { type: "levels" }, { n: fixtures().course.kus.length });
  },

  // ---- levels
  async getLevels() {
    levelNewKus();
    const s = S();
    const lines: string[] = [];
    for (const l of Object.values(s.levels)) {
      const ku = fixtures().course.kus.find((k) => k.id === l.ku_id)!;
      for (let i = 1; i < l.history.length; i++) lines.push(describeLevelChange(ku.short_title, l.history[i - 1].level, l.history[i].level, l.history[i].cause, l.history[i].at));
    }
    const due = precheck();
    return {
      overall_level: overall(), lectures: lectureLevels(), history_lines: lines, baseline_done: baselineDone(),
      next_check: due ? { lecture_n: due.lecture_n, title: due.title } : null, week: week(),
    };
  },

  async correctLevel(kuId, level, reasonChip, note, sourceScreen) {
    const previous = clone(S().levels[kuId]) as KuLevel;
    const from = previous?.level;
    mutate((s) => {
      const tl: KuLevel = s.levels[kuId] ?? { ku_id: kuId, level, source: "model", suggested_level: 1, reason: "", not_checked: false, provisional: false, history: [] };
      tl.level = level;
      tl.source = "student";
      tl.not_checked = false;
      tl.provisional = false;
      tl.history.push({ level, source: "student", at: now(), cause: "student" });
      s.levels[kuId] = tl;
    });
    track("level_corrected", { type: "ku", id: kuId }, { from, to: level, reason: reasonChip, note, source_screen: sourceScreen });
    return { previous };
  },

  async restoreLevel(previous) {
    mutate((s) => {
      s.levels[previous.ku_id] = previous;
    });
    track("undo", { type: "level", id: previous.ku_id });
  },

  async useSuggestedLevel(kuId) {
    mutate((s) => {
      const tl = s.levels[kuId];
      if (!tl) return;
      tl.level = tl.suggested_level;
      tl.source = "model";
      tl.history.push({ level: tl.level, source: "model", at: now(), cause: "use_suggested" });
    });
    track("level_corrected", { type: "ku", id: kuId }, { to: S().levels[kuId]?.level, source_screen: "use_suggested" });
  },

  async getLevelUpdates() {
    const c = [...S().level_updates].reverse().find((x) => !x.seen);
    if (!c) return null;
    return {
      id: c.id, lecture_n: c.lecture_n, lecture_title: lectureTitle(c.lecture_n),
      updates: c.updates.map((u) => ({ ...u, title: fixtures().course.kus.find((k) => k.id === u.ku_id)?.short_title ?? u.ku_id })),
    };
  },

  async dismissLevelUpdates(id) {
    mutate((s) => {
      const c = s.level_updates.find((x) => x.id === id);
      if (c) c.seen = true;
    });
  },

  async getCalibration() {
    const s = S();
    return { block1: calibrationBlock1(s.responses), block2: calibrationBlock2(s.next_session, fixtures().videos) };
  },

  // ---- playlist
  async getPlaylist() {
    levelNewKus();
    const s = S();
    const upcomingN = upcoming();
    if (!baselineDone()) {
      return { overall_level: null, cards: [], skipped: [], why: "", manual: false, total_seconds: 0, watched_count: 0, upcoming_lecture: upcomingN, current_entry_id: null, empty_message: null, precheck: null };
    }
    const { active: ordered, skipped } = displayOrder(s.playlist);
    // A video the student stopped early goes back to the top as soon as the pause has passed, without waiting for a
    // rebuild (plan D13). A manual order is the student's own and wins.
    const stopped = new Set(ordered.filter((e) => droppedEarly(s.progress[e.video_id], Boolean(s.watched[e.video_id]), cfg(), now())).map((e) => e.video_id));
    const active = s.playlist.manual_order ? ordered : [...ordered.filter((e) => stopped.has(e.video_id)), ...ordered.filter((e) => !stopped.has(e.video_id))];
    const current = active.find((e) => e.state === "todo")?.id ?? null;
    const cards = active.map((e) => card(videoById(e.video_id), e));
    const todo = cards.filter((c) => c.state === "todo");
    return {
      overall_level: overall(),
      cards,
      skipped: skipped.map((e) => card(videoById(e.video_id), e)),
      why: whyOrder({
        upcoming: upcomingN, manual: Boolean(s.playlist.manual_order), entries: active, videos: fixtures().videos, kus: fixtures().course.kus,
        resumeIds: s.playlist.manual_order ? [] : [...stopped],
      }),
      manual: Boolean(s.playlist.manual_order),
      total_seconds: todo.reduce((n, c) => n + c.duration_s, 0),
      watched_count: Object.keys(s.watched).length,
      upcoming_lecture: upcomingN,
      current_entry_id: current,
      empty_message: active.length === 0 && skipped.length === 0 ? `Your Lecture ${upcomingN} videos are being made. Check back soon.` : null,
      precheck: precheck(),
    };
  },

  async reorder(ids) {
    mutate((s) => {
      s.playlist.manual_order = ids;
    });
    track("reordered", { type: "playlist" }, { order: ids });
  },

  async resetOrder() {
    mutate((s) => {
      s.playlist.manual_order = null;
    });
    track("reordered", { type: "playlist" }, { reset: true });
  },

  async skip(entryId) {
    const e = entryFor(entryId);
    mutate((s) => {
      const x = s.playlist.entries.find((y) => y.id === entryId)!;
      x.state = "skipped";
      x.skip_reason = null;
    });
    track("skipped", { type: "video", id: e.video_id });
  },

  async undoSkip(entryId) {
    const e = entryFor(entryId);
    mutate((s) => {
      const x = s.playlist.entries.find((y) => y.id === entryId)!;
      x.state = s.watched[x.video_id] ? "watched" : "todo";
      x.skip_reason = null;
      s.known_videos = s.known_videos.filter((id) => id !== x.video_id);
    });
    track("undo", { type: "skip", id: e.video_id });
  },

  async setSkipReason(entryId, reason) {
    const e = entryFor(entryId);
    mutate((s) => {
      s.playlist.entries.find((y) => y.id === entryId)!.skip_reason = reason;
    });
    track("skip_reason", { type: "video", id: e.video_id }, { reason });
  },

  async getProveIt(videoId) {
    return itemById(videoById(videoId).prove_it_item_id);
  },

  async answerProveIt(entryId, choice) {
    const e = entryFor(entryId);
    const item = itemById(videoById(e.video_id).prove_it_item_id);
    addResponse(item, choice);
    const pass = choice !== "not_sure" && choice === item.correct_index;
    mutate((s) => {
      const x = s.playlist.entries.find((y) => y.id === entryId)!;
      if (pass) {
        if (!s.known_videos.includes(x.video_id)) s.known_videos.push(x.video_id);
      } else {
        x.state = s.watched[x.video_id] ? "watched" : "todo"; // "No problem, it's back in your playlist"
      }
    });
    track("prove_it_result", { type: "video", id: e.video_id }, { pass, choice });
    return { pass };
  },

  async keepSkipped(entryId) {
    mutate((s) => {
      s.playlist.entries.find((y) => y.id === entryId)!.state = "skipped";
    });
  },

  async getNextSession() {
    const s = S();
    const cur = currentNextSession(s.next_session, now(), cfg(), s.visit);
    if (!cur) return null;
    return { task: cur.task, video_title: videoById(cur.task.video_id).short_title, item: itemById(cur.task.item_id), remaining: cur.remaining };
  },

  async answerNextSession(taskId, choice) {
    const task = S().next_session.find((t) => t.id === taskId)!;
    const item = itemById(task.item_id);
    const correct = choice === item.correct_index;
    addResponse(item, choice);
    mutate((s) => {
      const t = s.next_session.find((x) => x.id === taskId)!;
      t.done = true;
      t.result = { choice, correct, at: now() };
      s.visit = { ...s.visit, handled: s.visit.handled + 1 };
    });
    track("next_session_answered", { type: "video", id: task.video_id }, { correct, jol: task.jol });
    if (!correct) rebuildPlaylist(true); // a miss queues a refresher; a manual order stays
    return { correct, item, jol: task.jol };
  },

  async dismissNextSession() {
    mutate((s) => {
      s.visit = { ...s.visit, handled: s.visit.handled + 1 };
    });
  },

  // ---- course
  async getCourseMap() {
    levelNewKus();
    const s = S();
    return {
      lectures: fixtures().course.lectures.map((lecture) => ({
        lecture,
        rows: fixtures().course.kus.filter((k) => k.lecture_n === lecture.n).map((ku) => {
          const video = ku.video_id ? videoById(ku.video_id) : null;
          const entry = video ? s.playlist.entries.find((e) => e.video_id === video.id) ?? null : null;
          let status: "watched" | "in_playlist" | "skipped" | "not_made" | "available" = "not_made";
          if (video) {
            if (entry?.state === "skipped") status = "skipped";
            else if (s.watched[video.id]) status = "watched";
            else if (entry) status = "in_playlist";
            else status = "available";
          }
          return {
            ku, topic_title: lectureTitle(ku.lecture_n), status,
            video: video ? card(video, entry) : null,
            notes: video ? s.notes.filter((n) => n.video_id === video.id) : [],
          };
        }),
      })),
    };
  },

  async addToPlaylist(videoId) {
    mutate((s) => {
      if (!s.added_videos.includes(videoId)) s.added_videos.push(videoId);
      const existing = s.playlist.entries.find((e) => e.video_id === videoId);
      if (existing) {
        if (existing.state === "skipped") existing.state = s.watched[videoId] ? "watched" : "todo";
      } else {
        s.playlist.entries.push({ id: `pl-${videoId}`, video_id: videoId, tag: "you_added", state: s.watched[videoId] ? "watched" : "todo", skip_reason: null, pos: s.playlist.entries.length });
      }
      s.known_videos = s.known_videos.filter((id) => id !== videoId);
    });
    ensureMade(videoById(videoId).ku_id);
    track("course_video_added", { type: "video", id: videoId });
  },

  // ---- player
  async getVariant(videoId) {
    const s = S();
    const video = videoById(videoId);
    const level = levelOf(video.ku_id);
    const made = s.made[video.ku_id] ?? null;
    const served = servedLevel(made ?? level, [video.file_level]);
    const rows = tailoringRows(video, served.level, fixtures().course.kus, fixtures().items, s.responses);
    const { active } = displayOrder(s.playlist);
    const idx = active.findIndex((e) => e.video_id === videoId);
    const after = idx >= 0 ? active.slice(idx + 1).find((e) => e.state === "todo") : undefined;
    const claims: ClaimView[] = video.claims.map((c) => {
      const rec = s.claims[`${videoId}:${c.idx}`];
      const seg = video.segments[c.segment_idx];
      return {
        ...c,
        verdict: rec?.verdict ?? null,
        note: rec?.note ?? "",
        slide_urls: c.slide_refs.map((r) => ({ slide: r.slide_number, url: slideUrl(r.slide_number), text: slideText(r.slide_number) })),
        span: [seg.start, seg.end],
      };
    });
    const view: VariantView = {
      video,
      ku_id: video.ku_id,
      level,
      made_level: made,
      served_level: served.level,
      fallback_note: served.note,
      prototype_note: video.file_level !== served.level || served.note !== null,
      review_status: effectiveReview(videoId),
      open_reports: s.reports.filter((r) => r.video_id === videoId && r.status === "open").length,
      checkpoint_item: itemById(video.checkpoint.item_id),
      checkpoint_answered: s.responses.some((r) => r.context === "checkpoint" && r.item_id === video.checkpoint.item_id),
      tailoring: rows,
      changes_count: changesCount(rows),
      claims,
      topic_title: lectureTitle(video.lecture_n),
      lecture_title: lectureTitle(video.lecture_n),
      position: idx >= 0 ? { index: idx, total: active.length } : null,
      next_video: after ? { id: after.video_id, title: videoById(after.video_id).short_title } : null,
    };
    return view;
  },

  async postCheckpointAnswer(a) {
    if (a.learning) validateLearningContext(a.learning);
    const previous = a.attemptId ? S().responses.find((r) => r.attempt_id === a.attemptId) : undefined;
    if (previous) {
      if (previous.video_id !== a.videoId || previous.choice !== a.choice || previous.confidence !== a.confidence || previous.hint_used !== a.hintUsed || previous.learning_session_id !== a.learning?.sessionId) throw new Error("Checkpoint attempt changed");
      return { correct: previous.correct === true, queuedForTomorrow: previous.correct === true && previous.confidence === "guess", responseId: previous.id };
    }
    const video = videoById(a.videoId);
    const item = itemById(video.checkpoint.item_id);
    if (!Number.isInteger(a.choice) || a.choice < 0 || a.choice >= item.options.length || !["certain", "pretty", "guess"].includes(a.confidence) || !Number.isFinite(a.latencyMs) || a.latencyMs < 0) throw new Error("Invalid checkpoint answer");
    const correct = a.choice === item.correct_index;
    const response = addResponse(item, a.choice, { confidence: a.confidence, hintUsed: a.hintUsed, latencyMs: a.latencyMs });
    mutate(() => { response.attempt_id = a.attemptId; response.learning_session_id = a.learning?.sessionId; response.video_id = video.id; });
    // wrong while certain: a misconception, so a clip that addresses it is made (plan: "Misconception clips")
    if (misconceptionClips.on && wantsMisconceptionClip({ correct, confidence: a.confidence, hintUsed: a.hintUsed })) {
      requestMisconceptionClip({ videoId: video.id, itemId: item.id, choice: a.choice, sessionId: a.learning?.sessionId ?? null });
    }
    const queued = correct && a.confidence === "guess";
    if (queued) mutate((s) => { s.flags[`guess:${a.videoId}`] = true; });
    track("checkpoint_answered", { type: "item", id: item.id }, { correct, confidence: a.confidence, hint_used: a.hintUsed, latency_ms: a.latencyMs });
    return { correct, queuedForTomorrow: queued, responseId: response.id };
  },

  async skipCheckpoint(videoId) {
    track("checkpoint_skipped", { type: "video", id: videoId });
  },

  async recordProgress(videoId, t, durationS) {
    mutate((s) => {
      const p = s.progress[videoId];
      s.progress[videoId] = { max_t: Math.max(p?.max_t ?? 0, t), duration_s: durationS, last_at: now() };
    });
  },

  async markWatched(videoId) {
    const video = videoById(videoId);
    ensureMade(video.ku_id);
    const t = now();
    mutate((s) => {
      const w = s.watched[videoId];
      s.watched[videoId] = w ? { ...w, last_at: t, views: w.views + 1 } : { first_at: t, last_at: t, views: 1 };
      const entry = s.playlist.entries.find((e) => e.video_id === videoId);
      if (entry && entry.state === "todo") entry.state = "watched";
      const open = s.next_session.find((x) => x.video_id === videoId && !x.done && x.expires_at > t);
      if (!open) s.next_session.push(createTask(video, t, cfg(), Boolean(s.flags[`guess:${videoId}`])));
      else if (s.flags[`guess:${videoId}`]) open.flagged_guess = true;
    });
    track("video_ended", { type: "video", id: videoId });
  },

  async postJol(videoId, jol) {
    mutate((s) => {
      const open = [...s.next_session].reverse().find((x) => x.video_id === videoId && !x.done);
      if (open) open.jol = jol;
    });
    track("jol_answered", { type: "video", id: videoId }, { jol });
  },

  async postSelfExplanation(videoId, mode, blanks, text) {
    mutate((s) => {
      s.self_explanations = s.self_explanations.filter((x) => x.video_id !== videoId);
      s.self_explanations.push({ video_id: videoId, mode, blanks, text, at: now() });
    });
    track("self_explanation_saved", { type: "video", id: videoId }, { mode, chars: (text || blanks.join(" ")).length });
  },

  async postDifficulty(videoId, d) {
    mutate((s) => {
      s.difficulty[videoId] = d;
    });
    track("difficulty_rated", { type: "video", id: videoId }, { rating: d });
  },

  async listNotes(videoId) {
    return S().notes.filter((n) => n.video_id === videoId).sort((a, b) => a.video_t - b.video_t).map((n) => ({ id: n.id, video_t: n.video_t, text: n.text }));
  },

  async addNote(videoId, videoT, text) {
    mutate((s) => {
      s.notes.push({ id: uid("note"), video_id: videoId, video_t: videoT, text, at: now() });
    });
    track("note_saved", { type: "video", id: videoId }, { video_t: videoT, chars: text.length });
  },

  async updateNote(noteId, text) {
    const note = S().notes.find((n) => n.id === noteId);
    if (!note) throw new Error(`unknown note ${noteId}`);
    mutate((s) => {
      s.notes = s.notes.map((n) => (n.id === noteId ? { ...n, text } : n));
    });
    track("note_saved", { type: "video", id: note.video_id }, { video_t: note.video_t, chars: text.length, edited: true });
  },

  async deleteNote(noteId) {
    const note = S().notes.find((n) => n.id === noteId);
    if (!note) return;
    mutate((s) => {
      s.notes = s.notes.filter((n) => n.id !== noteId);
    });
    track("note_deleted", { type: "video", id: note.video_id }, { video_t: note.video_t });
  },

  async postClaimVerdict(videoId, claimIdx, verdict, note) {
    mutate((s) => {
      s.claims[`${videoId}:${claimIdx}`] = { video_id: videoId, claim_idx: claimIdx, verdict, note, at: now() };
    });
    track("claim_verdict", { type: "claim", id: `${videoId}:${claimIdx}` }, { verdict });
  },

  async postReport(videoId, category, videoT, note) {
    await mockApi.reportProblem({ target: "video", video_id: videoId, category, video_t: videoT, note });
  },

  async reportProblem(report) {
    const r = checkReport(report);
    const id = uid("rep");
    mutate((s) => {
      s.reports.push({ id, ...r, status: "open", at: now() });
    });
    const object = r.target === "video" ? { type: "video", id: r.video_id } : r.target === "question" ? { type: "item", id: r.item_id } : { type: "app" };
    track("error_reported", object, { target: r.target, category: r.category, video_t: r.video_t, report_id: id });
    return { id };
  },

  async getReportTargets() {
    const s = S();
    const seen = (id: string) => Math.max(s.progress[id]?.last_at ?? 0, s.watched[id]?.last_at ?? 0) || null;
    const videos = fixtures().videos
      .map((v) => ({ video_id: v.id, title: v.short_title || v.title, lecture_n: v.lecture_n, duration_s: v.duration_s, last_seen_at: seen(v.id) }))
      .sort((a, b) => (b.last_seen_at ?? 0) - (a.last_seen_at ?? 0) || a.lecture_n - b.lecture_n);
    const answered = new Map<string, number>();
    for (const r of s.responses) answered.set(r.item_id, Math.max(answered.get(r.item_id) ?? 0, r.at));
    const questions = [...answered]
      .sort((a, b) => b[1] - a[1])
      .flatMap(([item_id, at]) => {
        const item = findItem(item_id);
        return item ? [{ item_id, stem: item.stem, answered_at: at }] : [];
      })
      .slice(0, REPORT_QUESTIONS_SHOWN);
    return { videos, questions };
  },

  // ---- study questionnaires: none is asked (see notAsked)
  async getStudyTasks() {
    return [];
  },

  async getBattery(id) {
    return notAsked(id);
  },

  async saveBatteryAnswers(id) {
    notAsked(id);
  },

  async submitBattery(id) {
    notAsked(id);
  },

  async snoozeBattery(id) {
    notAsked(id);
  },

  async exportStudyCsv() {
    const s = S();
    return studyCsv([{ participant_code: s.participant_code, condition: s.condition, study: s.study }]);
  },

  // ---- data rights
  async exportMyData() {
    const s = S();
    track("data_downloaded", { type: "export" });
    return {
      profile: { levels: s.levels, made: s.made, sittings: s.sittings, overall_level: overall(), consent: s.consent, condition: s.condition },
      responses: s.responses, events: s.events, notes: s.notes, self_explanations: s.self_explanations, settings: s.settings,
      study: s.study, learning_sessions: s.learning_sessions, misconception_requests: s.misconception_requests ?? [],
    };
  },

  async resetModel() {
    mutate((s) => {
      const assessment = s.responses.filter((r) => r.context === "assessment");
      s.archived_models.push({ at: now(), levels: clone(s.levels), assessment_responses: assessment });
      // start over: the retaken check draws fresh evidence; watch history, notes and video answers stay
      s.responses = s.responses.filter((r) => r.context !== "assessment");
      s.levels = {};
      s.made = {};
      s.sittings = {};
      s.level_updates = [];
      s.picked_own = false;
      s.playlist = { entries: [], manual_order: null, built_at_week: week() };
    });
    track("model_reset", { type: "model" });
  },
};
