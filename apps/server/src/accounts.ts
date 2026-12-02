import { rmSync } from "node:fs";
import { join } from "node:path";
import type { Db } from "./db";

/**
 * Deleting an account from the app (Profile > Delete account; Apple requires it of any app that creates accounts).
 *
 * What is the student's own goes: their sign-in (email, allowlist entry, sessions, sign-in links and codes), their
 * study code, progress, answers, questionnaires, research events and consent (all in their user rows), and the files
 * they uploaded that nobody else uses. What the course shares stays, as the consent text says: a syllabus or slide deck
 * that became the course's, and the questions and videos made from them. Those rows name the student who first
 * uploaded or asked for them; they are handed to DELETED_USER, which can never sign in.
 */
export const DELETED_USER = "u-deleted";

export function deleteAccount(db: Db, filesDir: string, userId: string, now = Date.now()): void {
  const user = db.prepare("SELECT email FROM users WHERE id = ?").get(userId) as { email: string } | undefined;
  if (!user || userId === DELETED_USER) return;
  const syllabi = db.prepare("SELECT id, file_path FROM syllabus_uploads WHERE user_id = ?").all(userId) as { id: string; file_path: string }[];
  const slides = db
    .prepare("SELECT s.id, s.file_path FROM syllabus_slides s JOIN syllabus_uploads u ON u.id = s.syllabus_id WHERE u.user_id = ?")
    .all(userId) as { id: string; file_path: string }[];
  const decks = db.prepare("SELECT id, file_path FROM deck_uploads WHERE user_id = ?").all(userId) as { id: string; file_path: string }[];
  // a deck's first upload is the deck (same id and file), and a course keeps the syllabus it was made from
  const shared = (f: { id: string; file_path: string }) =>
    !!db.prepare("SELECT 1 FROM decks WHERE id = ? OR file_path = ?").get(f.id, f.file_path)
    || !!db.prepare("SELECT 1 FROM courses WHERE syllabus_path = ?").get(f.file_path);
  const own = [...syllabi, ...slides, ...decks].filter((f) => !shared(f));

  db.exec("SAVEPOINT delete_account");
  try {
    db.prepare("INSERT OR IGNORE INTO users (id, email, participant_code, created_at, self_registered) VALUES (?, 'deleted account', 'S-00000', ?, 1)")
      .run(DELETED_USER, now);
    db.prepare("UPDATE courses SET created_by = ? WHERE created_by = ?").run(DELETED_USER, userId);
    for (const table of ["decks", "video_requests", "misconception_requests"]) {
      db.prepare(`UPDATE ${table} SET first_user_id = ? WHERE first_user_id = ?`).run(DELETED_USER, userId);
    }
    // work still waiting on their own uploads, or on placing their decks, would find nothing to work on
    const targets = [...syllabi, ...decks].filter((f) => !shared(f)).map((f) => f.id).concat(userId);
    const stop = db.prepare("UPDATE jobs SET status = 'failed', error = 'account deleted', finished_at = ? WHERE target_id = ? AND status IN ('queued', 'claimed')");
    for (const target of targets) stop.run(now, target);
    db.prepare("DELETE FROM login_codes WHERE email = ?").run(user.email);
    db.prepare("DELETE FROM login_links WHERE email = ?").run(user.email);
    db.prepare("DELETE FROM allowlist WHERE email = ?").run(user.email);
    // the rest of their rows (sessions, state, profile, courses joined, uploads, study clock) go with it (ON DELETE CASCADE)
    db.prepare("DELETE FROM users WHERE id = ?").run(userId);
    db.exec("RELEASE delete_account");
  } catch (error) {
    db.exec("ROLLBACK TO delete_account; RELEASE delete_account");
    throw error;
  }
  for (const f of own) {
    rmSync(f.file_path, { force: true });
    rmSync(join(filesDir, "previews", f.id), { recursive: true, force: true });
  }
}
