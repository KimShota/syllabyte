import type { AppSettings, Course, Emphasis, KuLevel, Level, SittingState, Tone } from "../types";
import { week0Lectures } from "./assessment";
import { lecturesInOrder } from "./lectures";

/**
 * Which videos a student needs made (plan/slide-uploads-plan.md U18): every KU of a lecture whose levels a sitting has
 * set, at the student's level for it, unless one was already made for them (D15: made once, never remade). A lecture's
 * levels are set by the baseline when it covered the lecture, else by the lecture's own check. Provisional levels from
 * the baseline never start a video: the check would only lock a guess in. KUs added to a lecture after its check
 * (U10) are included as soon as they have a level. Uploaded prechecks also release individual KUs as their answers
 * settle their levels, before the full sitting finishes. In course order, so the earliest lecture is made first.
 */
export interface VideoRequest {
  ku_id: string;
  lecture_n: number;
  level: Level;
  /** how the video explains things: the emphasis of the sitting that set the KU's level (kuEmphasis) */
  emphasis: Emphasis;
  /** how its characters talk: the tone of the sitting that set the KU's level (kuTone) */
  tone: Tone;
}

/** The tone a student's setting asks for now, casual when they have none: the tone of the next lecture they start. */
export const studentTone = (settings: Partial<AppSettings> | undefined): Tone => (settings?.dialogue_tone === "academic" ? "academic" : "casual");

/**
 * The sitting that set a KU's level, so its video's emphasis and tone: its own lecture's check once it has an answer
 * (or settled the KU, or finished), else the baseline that covered its lecture, else its own lecture's check not yet
 * started. A review question in a later check never counts.
 */
function levelSitting(course: Course, sittings: Record<string, SittingState>, kuId: string): SittingState | undefined {
  const ku = course.kus.find((k) => k.id === kuId);
  if (!ku) return undefined;
  const own = sittings[`lecture-${ku.lecture_n}`];
  if (own && (own.finished_at || own.settled_ku_ids?.includes(kuId) || own.answered_ids.length)) return own;
  const w0 = sittings.week0;
  if (w0 && (w0.lectures ?? week0Lectures(course)).includes(ku.lecture_n)) return w0;
  return own;
}

/**
 * The emphasis a KU's video is made with (plan/explanation-emphasis-plan.md D4): the one chosen for the sitting that
 * set its level. Balanced when that sitting has none (it predates the choice) or there is no such sitting.
 */
export function kuEmphasis(course: Course, sittings: Record<string, SittingState>, kuId: string): Emphasis {
  return levelSitting(course, sittings, kuId)?.emphasis ?? "balanced";
}

/**
 * The tone a KU's video is made in (plan/dialogue-tone-plan.md): the one fixed on the sitting that set its level, at
 * its first answer. A change of setting after that waits for the next lecture: the lecture's videos keep their tone,
 * and none is made twice. `setting` (studentTone) for a sitting not started yet, or one from before tones were fixed.
 */
export function kuTone(course: Course, sittings: Record<string, SittingState>, kuId: string, setting: Tone): Tone {
  return levelSitting(course, sittings, kuId)?.tone ?? setting;
}

/**
 * The student's last choice in the course: the emphasis of their latest-started sitting that has one (on a tie, the
 * one added last: sittings are kept in the order they were made).
 */
export function lastEmphasis(sittings: Record<string, SittingState>): Emphasis | null {
  let last: SittingState | null = null;
  for (const st of Object.values(sittings)) if (st.emphasis && (!last || st.started_at >= last.started_at)) last = st;
  return last?.emphasis ?? null;
}

export function lecturesWithSetLevels(course: Course, sittings: Record<string, SittingState>): Set<number> {
  const set = new Set<number>();
  const w0 = sittings.week0;
  if (w0?.finished_at) for (const n of w0.lectures ?? week0Lectures(course)) set.add(n);
  for (const st of Object.values(sittings)) if (st.kind === "lecture" && st.finished_at && st.lecture_n !== null) set.add(st.lecture_n);
  return set;
}

export function videoRequests(
  course: Course,
  sittings: Record<string, SittingState>,
  levels: Record<string, KuLevel>,
  made: Record<string, Level>,
  /** the student's setting now (studentTone), for a lecture whose tone isn't fixed yet */
  tone: Tone = "casual",
): VideoRequest[] {
  const set = lecturesWithSetLevels(course, sittings);
  const settled = new Set(course.config.questions_on_demand
    ? Object.values(sittings).filter((s) => s.kind === "lecture").flatMap((s) => s.settled_ku_ids ?? [])
    : []);
  const rank = new Map(lecturesInOrder(course).map((l, i) => [l.n, i]));
  return [...course.kus]
    .filter((k) => (set.has(k.lecture_n) || settled.has(k.id)) && levels[k.id] && made[k.id] === undefined)
    .sort((a, b) => (rank.get(a.lecture_n) ?? 0) - (rank.get(b.lecture_n) ?? 0))
    .map((k) => ({ ku_id: k.id, lecture_n: k.lecture_n, level: levels[k.id].level, emphasis: kuEmphasis(course, sittings, k.id), tone: kuTone(course, sittings, k.id, tone) }));
}
