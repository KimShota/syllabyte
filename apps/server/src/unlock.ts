import { lectureStandings, unlockLectureAsResearcher, type LectureStanding } from "@syllabyte/core/api/mock";
import { getState } from "@syllabyte/core/store";
import type { User } from "./auth";
import type { Courses } from "./courses";
import type { Db } from "./db";
import type { StateRunner } from "./runner";

/**
 * A researcher's view of where a student stands in each lecture, and the way to open one for a student who is stuck
 * (packages/core/src/logic/unlock.ts). Both run on the course the student is in now.
 */
function studentOf(db: Db, courses: Courses, code: string): User {
  const user = db.prepare("SELECT * FROM users WHERE participant_code = ?").get(code) as User | undefined;
  if (!user) throw new Error(`no participant ${code}`);
  if (!courses.courseOf(user.id)) throw new Error(`${code} has no course yet`);
  return user;
}

export function standings(db: Db, courses: Courses, runner: StateRunner, code: string): Promise<LectureStanding[]> {
  return runner.run(studentOf(db, courses, code), null, () => lectureStandings());
}

export interface UnlockResult {
  participant_code: string;
  opened: number;
  reason: string;
  /** earlier lectures the student had not completed, counted as complete from now on */
  passed_over: number[];
}

export function unlockLecture(db: Db, courses: Courses, runner: StateRunner, code: string, reason: string, lectureN?: number): Promise<UnlockResult> {
  const why = reason.trim().slice(0, 300);
  if (!why) throw new Error("give a reason: it is kept with the student's record");
  return runner.run(studentOf(db, courses, code), null, () => {
    const before = new Set(Object.entries(getState().lecture_progress ?? {}).filter(([, r]) => r.completed_at).map(([n]) => Number(n)));
    const opened = unlockLectureAsResearcher(why, lectureN);
    const passed_over = Object.entries(getState().lecture_progress ?? {}).filter(([n, r]) => r.completed_at && !before.has(Number(n))).map(([n]) => Number(n));
    return { participant_code: code, opened, reason: why, passed_over };
  });
}
