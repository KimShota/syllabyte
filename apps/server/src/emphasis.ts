import { EMPHASES, type DemoState, type Emphasis, type SittingState } from "@syllabyte/core/types";
import type { Db } from "./db";

/**
 * The explanation emphasis for researchers (plan/explanation-emphasis-plan.md D2): the export of every choice and of
 * the emphasis each video was made with, and the support override.
 */

const COLUMNS = [
  "row", "participant_code", "condition", "course_id", "lecture_n", "sitting_id", "ku_id", "level", "emphasis", "chosen",
  "changed_by_researcher", "started_at", "answered", "finished_at", "tone",
] as const;

const iso = (ms: number | null | undefined) => (typeof ms === "number" ? new Date(ms).toISOString() : null);
const cell = (v: unknown) => {
  if (v === null || v === undefined) return "";
  const t = String(v);
  return /[",\n]/.test(t) ? `"${t.replaceAll('"', '""')}"` : t;
};

/**
 * One "sitting" row per lecture check (its emphasis; chosen=false when it predates the choice and counts as balanced),
 * then one "video" row per KU whose video was made for the student, with the emphasis and the dialogue tone
 * (plan/dialogue-tone-plan.md) it was made with. A sitting row's tone: fixed at its first answer, else the student's
 * setting now. Consenting participants only, every course they are in.
 */
export function emphasisCsv(db: Db): string {
  const lines = [COLUMNS.join(",")];
  const push = (cells: Record<(typeof COLUMNS)[number], unknown>) => lines.push(COLUMNS.map((c) => cell(cells[c])).join(","));
  const profiles = db.prepare("SELECT user_id, json FROM user_profile ORDER BY user_id").all() as { user_id: string; json: string }[];
  const docs = db.prepare("SELECT course_id, json FROM course_state WHERE user_id = ? ORDER BY course_id");
  for (const p of profiles) {
    const profile = JSON.parse(p.json) as Partial<DemoState>;
    if (profile.consent !== "research") continue;
    const who = { participant_code: profile.participant_code ?? null, condition: profile.condition ?? null };
    const setting = profile.settings?.dialogue_tone === "academic" ? "academic" : "casual";
    for (const d of docs.all(p.user_id) as { course_id: string; json: string }[]) {
      const doc = JSON.parse(d.json) as Partial<DemoState>;
      const sittings = Object.values(doc.sittings ?? {}).sort((a, b) => a.started_at - b.started_at);
      for (const st of sittings) {
        push({
          row: "sitting", ...who, course_id: d.course_id, lecture_n: st.lecture_n, sitting_id: st.id, ku_id: null, level: null,
          emphasis: st.emphasis ?? "balanced", chosen: Boolean(st.emphasis), changed_by_researcher: Boolean(st.emphasis_changes?.length),
          started_at: iso(st.started_at), answered: st.answered_ids.length, finished_at: iso(st.finished_at), tone: st.tone ?? setting,
        });
      }
      for (const [ku, level] of Object.entries(doc.made ?? {})) {
        push({
          row: "video", ...who, course_id: d.course_id, lecture_n: null, sitting_id: null, ku_id: ku, level,
          emphasis: doc.made_emphasis?.[ku] ?? "balanced", chosen: null, changed_by_researcher: null, started_at: null, answered: null, finished_at: null,
          tone: doc.made_tone?.[ku] ?? "casual",
        });
      }
    }
  }
  return lines.join("\n") + "\n";
}

export class EmphasisError extends Error {
  constructor(message: string, readonly status: 400 | 404) {
    super(message);
  }
}

/**
 * A researcher sets a lecture check's emphasis for a student who asked (support cases only). Only the lecture's videos
 * not made yet follow it: one made is the student's for good (D15). The change is kept on the sitting.
 */
export function overrideEmphasis(db: Db, body: { participant_code?: unknown; course_id?: unknown; lecture_n?: unknown; emphasis?: unknown }, now = Date.now()) {
  const { participant_code: code, course_id: courseId, lecture_n: n, emphasis } = body;
  if (typeof code !== "string" || typeof courseId !== "string" || !Number.isInteger(n)) throw new EmphasisError("participant_code, course_id and lecture_n are required", 400);
  if (!(EMPHASES as readonly unknown[]).includes(emphasis)) throw new EmphasisError(`emphasis must be one of ${EMPHASES.join(", ")}`, 400);
  const user = db.prepare("SELECT id FROM users WHERE participant_code = ?").get(code) as { id: string } | undefined;
  if (!user) throw new EmphasisError("no such participant", 404);
  const row = db.prepare("SELECT json FROM course_state WHERE user_id = ? AND course_id = ?").get(user.id, courseId) as { json: string } | undefined;
  const id = `lecture-${n as number}`;
  const doc = row ? (JSON.parse(row.json) as Partial<DemoState>) : null;
  const st: SittingState | undefined = doc?.sittings?.[id];
  if (!doc || !st) throw new EmphasisError(`that participant has no lecture ${n as number} check in this course`, 404);
  const from = st.emphasis ?? null;
  st.emphasis = emphasis as Emphasis;
  st.emphasis_changes = [...(st.emphasis_changes ?? []), { from, to: emphasis as Emphasis, at: now, by: "researcher" }];
  db.prepare("UPDATE course_state SET json = ?, updated_at = ? WHERE user_id = ? AND course_id = ?").run(JSON.stringify(doc), now, user.id, courseId);
  return { participant_code: code, course_id: courseId, lecture_n: n as number, from, to: emphasis as Emphasis, user_id: user.id, doc };
}
