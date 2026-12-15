import type { Course, LectureProgressRecord, ResponseRecord, SittingState, Video, WatchRecord } from "../types";
import { lecturesInOrder } from "./lectures";

/**
 * When a lecture opens in an uploaded course: when the one before it is complete, whatever the date. Complete means its
 * pre-check is finished, every available video is watched, and the quiz inside each of them is answered (right or
 * wrong; a skipped quiz is not answered). It replaced "lecture N's check opens in calendar week N" (2026-12-15).
 *
 * What opened and what was completed is recorded on the student's state (`lecture_progress`), so nothing that opened
 * closes again: not when a failed video is made after all, and not when slides are later placed before it.
 */

export type LectureProgress = Record<number, LectureProgressRecord>;

export interface UnlockInput {
  course: Course;
  /** the videos this student can play now */
  videos: Video[];
  sittings: Record<string, SittingState>;
  watched: Record<string, WatchRecord>;
  responses: ResponseRecord[];
  progress: LectureProgress;
  /** KUs whose video could not be made (it failed for good, until a researcher retries it) */
  failedKus: ReadonlySet<string>;
  /** videos a reviewer hid: the student can't watch them, so nothing waits for them */
  hidden: (videoId: string) => boolean;
}

/** What a lecture still needs before it is complete. */
export interface LectureGate {
  check_done: boolean;
  /** KUs whose video is still to be made */
  being_made: string[];
  /** KUs whose video could not be made: they hold nothing back while the lecture has others */
  failed: string[];
  unwatched: string[];
  /** watched, but the quiz inside was skipped or never reached */
  unanswered: string[];
  complete: boolean;
}

const kusOf = (course: Course, n: number) => course.kus.filter((k) => k.lecture_n === n);

/**
 * The lectures this student may work on: opened by the rule or a researcher, or with a check they already started; for a
 * student with none yet, the first that teaches something.
 */
export function openLectures(course: Course, progress: LectureProgress, sittings: Record<string, SittingState>): Set<number> {
  const open = new Set(
    course.lectures.map((l) => l.n).filter((n) => {
      const st = sittings[`lecture-${n}`];
      return Boolean(progress[n]) || Boolean(st && (st.finished_at || st.answered_ids.length));
    }),
  );
  const first = open.size ? null : nextLecture(course, open);
  return first === null ? open : new Set([first]);
}

export function lectureGate(input: UnlockInput, n: number): LectureGate {
  const videoOf = new Map(input.videos.map((v) => [v.ku_id, v]));
  const answered = new Set(input.responses.filter((r) => r.context === "checkpoint").map((r) => r.item_id));
  const out: LectureGate = { check_done: Boolean(input.sittings[`lecture-${n}`]?.finished_at), being_made: [], failed: [], unwatched: [], unanswered: [], complete: false };
  let seen = 0;
  for (const ku of kusOf(input.course, n)) {
    const v = videoOf.get(ku.id);
    if (!v) (input.failedKus.has(ku.id) ? out.failed : out.being_made).push(ku.id);
    else if (input.hidden(v.id)) continue;
    else if (!input.watched[v.id]) out.unwatched.push(ku.id);
    else {
      seen += 1;
      if (input.course.config.unlock_requires_quizzes !== false && !answered.has(v.checkpoint.item_id)) out.unanswered.push(ku.id);
    }
  }
  // every video failed: an outage, not one bad video, so the lecture waits for a retry instead of being passed over
  const outage = seen === 0 && out.failed.length > 0;
  out.complete = out.check_done && !out.being_made.length && !out.unwatched.length && !out.unanswered.length && !outage;
  return out;
}

/**
 * The next lecture to open: the first in teaching order that isn't open. One with nothing to teach (or whose slides
 * could not be read) is passed over; one whose slides are still being analyzed is waited for (null).
 */
export function nextLecture(course: Course, open: ReadonlySet<number>): number | null {
  for (const l of lecturesInOrder(course)) {
    if (open.has(l.n)) continue;
    if (l.pending) return null;
    if (kusOf(course, l.n).length) return l.n;
  }
  return null;
}

/** The lecture the student is on: the first open one whose check is due, else the first not complete, else the last. */
export function currentLecture(course: Course, progress: LectureProgress, sittings: Record<string, SittingState>): number {
  const order = lecturesInOrder(course);
  const open = openLectures(course, progress, sittings);
  const mine = order.filter((l) => open.has(l.n));
  const left = mine.filter((l) => !progress[l.n]?.completed_at);
  const due = left.find((l) => !sittings[`lecture-${l.n}`]?.finished_at);
  return (due ?? left[0] ?? mine[mine.length - 1] ?? order[0])?.n ?? 0;
}

/**
 * The records to add now: open lectures that became complete, and the next lecture once every open one is. Empty when
 * nothing changed.
 */
export function advanceLectures(input: UnlockInput, now: number): LectureProgress {
  const { course, progress, sittings } = input;
  const open = openLectures(course, progress, sittings);
  const out: LectureProgress = {};
  let allDone = true;
  for (const n of open) {
    if (progress[n]?.completed_at) continue;
    const record = progress[n] ?? { opened_at: sittings[`lecture-${n}`]?.started_at ?? now };
    if (lectureGate(input, n).complete) out[n] = { ...record, completed_at: now };
    else {
      allDone = false;
      if (!progress[n]) out[n] = record;
    }
  }
  const next = allDone ? nextLecture(course, open) : null;
  if (next !== null) out[next] = { opened_at: now };
  return out;
}

/**
 * A researcher opens a lecture for a student who is stuck: the lectures before it count as complete from now on, and
 * the records say who did it and why.
 */
export function openByResearcher(input: UnlockInput, n: number, reason: string, now: number): LectureProgress {
  const order = lecturesInOrder(input.course);
  const at = order.findIndex((l) => l.n === n);
  if (at < 0) throw new Error(`the course has no lecture ${n}`);
  if (order[at].pending || !kusOf(input.course, n).length) throw new Error(`lecture ${n} has no topics yet`);
  const open = openLectures(input.course, input.progress, input.sittings);
  if (open.has(n)) throw new Error(`lecture ${n} is already open`);
  const by = { by: "researcher" as const, reason };
  const out: LectureProgress = {};
  // the open ones anywhere in the order too: an unfinished one would hold back the lecture after this
  for (const [i, l] of order.entries()) {
    if ((i >= at && !open.has(l.n)) || input.progress[l.n]?.completed_at || !kusOf(input.course, l.n).length) continue;
    out[l.n] = { ...(input.progress[l.n] ?? { opened_at: now }), completed_at: now, completed_by: by };
  }
  out[n] = { opened_at: now, opened_by: by };
  return out;
}
