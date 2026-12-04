import { mkdirSync } from "node:fs";
import { dirname } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { migrateStates } from "./state";

export type Db = DatabaseSync;
export type Role = "student" | "instructor" | "researcher";
export const ROLES: readonly Role[] = ["student", "instructor", "researcher"];

/**
 * One SQLite file. A pilot is a few dozen students, each with one saved state document, so a single file (WAL mode,
 * backed up nightly) is enough, with nothing to run beside the server. `:memory:` is for tests.
 */
const SCHEMA = `
CREATE TABLE IF NOT EXISTS allowlist (
  email    TEXT PRIMARY KEY,
  role     TEXT NOT NULL CHECK (role IN ('student', 'instructor', 'researcher')),
  added_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
  id               TEXT PRIMARY KEY,
  email            TEXT NOT NULL UNIQUE,
  participant_code TEXT NOT NULL UNIQUE,
  self_registered  INTEGER NOT NULL DEFAULT 0,
  created_at       INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS login_codes (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  email      TEXT NOT NULL,
  code_hash  TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL,
  attempts   INTEGER NOT NULL DEFAULT 0,
  used       INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS login_codes_email ON login_codes (email, created_at);
CREATE TABLE IF NOT EXISTS login_links (
  token_hash TEXT PRIMARY KEY,
  email TEXT NOT NULL,
  redirect_url TEXT NOT NULL,
  intent TEXT NOT NULL DEFAULT 'signin' CHECK (intent IN ('signin', 'signup')),
  created_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL,
  used INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS login_links_email ON login_links (email, created_at);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id    TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  created_at INTEGER NOT NULL,
  last_seen  INTEGER NOT NULL,
  expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS study_clock (
  user_id   TEXT PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
  offset_ms INTEGER NOT NULL DEFAULT 0
);
-- The student's saved state before several courses: one document each. Kept as a backup; src/state.ts migrates it into
-- user_profile and course_state and nothing writes it any more.
CREATE TABLE IF NOT EXISTS user_state (
  user_id    TEXT PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
  json       TEXT NOT NULL,
  updated_at INTEGER NOT NULL
);
-- Saved state in two layers (src/state.ts): the student's profile, and one document per course. course_id "" is the demo
-- course (a student who has none), so it is not a foreign key.
CREATE TABLE IF NOT EXISTS user_profile (
  user_id    TEXT PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
  json       TEXT NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS course_state (
  user_id    TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  course_id  TEXT NOT NULL,
  json       TEXT NOT NULL,
  updated_at INTEGER NOT NULL,
  PRIMARY KEY (user_id, course_id)
);
-- The course a student is in now, when they have several (src/courses.ts courseOf). Without a row: their first course.
CREATE TABLE IF NOT EXISTS active_course (
  user_id   TEXT PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
  course_id TEXT NOT NULL REFERENCES courses (id) ON DELETE CASCADE
);

-- Uploaded courses (plan/slide-uploads-plan.md). A course is shared by everyone whose syllabus has the same normalized
-- text (syllabus_key); each deck is processed once per course.
CREATE TABLE IF NOT EXISTS syllabus_uploads (
  id         TEXT PRIMARY KEY,
  user_id    TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  file_name  TEXT NOT NULL,
  file_path  TEXT NOT NULL,
  status     TEXT NOT NULL CHECK (status IN ('reading', 'joined', 'created', 'failed')),
  course_id  TEXT REFERENCES courses (id),
  error      TEXT,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS courses (
  id                    TEXT PRIMARY KEY,
  syllabus_key          TEXT NOT NULL UNIQUE,
  code                  TEXT NOT NULL DEFAULT '',
  name                  TEXT NOT NULL,
  syllabus_text         TEXT NOT NULL,
  syllabus_path         TEXT NOT NULL,
  status                TEXT NOT NULL CHECK (status IN ('reading', 'ready', 'failed')),
  schedule_found        INTEGER,
  -- the syllabus's schedule, as topic hints for placing decks (V1): a JSON list of titles
  topics_json           TEXT NOT NULL DEFAULT '[]',
  created_by            TEXT NOT NULL REFERENCES users (id),
  created_at            INTEGER NOT NULL,
  lectures_confirmed_at INTEGER
);
-- A syllabus that belongs to another course (U17): the researcher pointed it there, or merged its course into that one.
CREATE TABLE IF NOT EXISTS syllabus_aliases (
  syllabus_key TEXT PRIMARY KEY,
  course_id    TEXT NOT NULL REFERENCES courses (id) ON DELETE CASCADE,
  added_at     INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS course_members (
  course_id TEXT NOT NULL REFERENCES courses (id) ON DELETE CASCADE,
  user_id   TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  joined_at INTEGER NOT NULL,
  PRIMARY KEY (course_id, user_id)
);
-- One per confirmed deck (V1-V3). n: the lecture's id within the course, never reused or changed; position: the
-- teaching order (a deck placed between two lectures takes a position between theirs).
CREATE TABLE IF NOT EXISTS lectures (
  id        TEXT PRIMARY KEY,
  course_id TEXT NOT NULL REFERENCES courses (id) ON DELETE CASCADE,
  n         INTEGER NOT NULL,
  title     TEXT NOT NULL,
  week      INTEGER,
  source    TEXT NOT NULL CHECK (source IN ('syllabus', 'upload')),
  position  REAL,
  UNIQUE (course_id, n)
);
CREATE TABLE IF NOT EXISTS decks (
  id            TEXT PRIMARY KEY,
  course_id     TEXT NOT NULL REFERENCES courses (id) ON DELETE CASCADE,
  -- set when its first uploader confirms the placement
  lecture_id    TEXT REFERENCES lectures (id),
  content_key   TEXT NOT NULL,
  file_name     TEXT NOT NULL,
  -- the uploaded file as it came (a PowerPoint is converted on the worker each time it is read)
  file_path     TEXT NOT NULL,
  -- the parse: page count, each page's text and key, the first page's title, the reader's summary (V1)
  parse_json    TEXT NOT NULL,
  -- the placement call's suggestion until the deck is placed: {position, sure}
  suggestion_json TEXT,
  status        TEXT NOT NULL CHECK (status IN ('unplaced', 'queued', 'processing', 'ready', 'failed')),
  -- the DeckResult (packages/core/src/logic/assemble.ts) once processed
  result_json   TEXT,
  first_user_id TEXT NOT NULL REFERENCES users (id),
  created_at    INTEGER NOT NULL,
  placed_at     INTEGER,
  ready_at      INTEGER,
  error         TEXT,
  UNIQUE (course_id, content_key)
);
-- Every slide file any student uploaded, and what became of it (also the research log for updated versions, U12).
-- Slides saved with a syllabus before its course is known. Transferred to deck_uploads when the syllabus resolves.
CREATE TABLE IF NOT EXISTS syllabus_slides (
  id TEXT PRIMARY KEY,
  syllabus_id TEXT NOT NULL REFERENCES syllabus_uploads (id) ON DELETE CASCADE,
  file_name TEXT NOT NULL,
  file_path TEXT NOT NULL,
  byte_size INTEGER NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS deck_uploads (
  id         TEXT PRIMARY KEY,
  user_id    TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  course_id  TEXT NOT NULL REFERENCES courses (id) ON DELETE CASCADE,
  file_name  TEXT NOT NULL,
  file_path  TEXT NOT NULL,
  byte_size  INTEGER NOT NULL,
  status     TEXT NOT NULL CHECK (status IN ('reading', 'read', 'confirmed', 'failed')),
  deck_id    TEXT REFERENCES decks (id),
  outcome    TEXT CHECK (outcome IN ('new', 'existing', 'extra_part', 'updated_version', 'over_cap', 'unreadable')),
  created_at INTEGER NOT NULL,
  error      TEXT
);
-- Prerequisite links added after a deck was processed (U7): ku_id builds on prereq_id.
CREATE TABLE IF NOT EXISTS ku_links (
  course_id TEXT NOT NULL REFERENCES courses (id) ON DELETE CASCADE,
  ku_id     TEXT NOT NULL,
  prereq_id TEXT NOT NULL,
  added_at  INTEGER NOT NULL,
  PRIMARY KEY (course_id, ku_id, prereq_id)
);
-- Work for the Python worker: kind 'syllabus' (read it, then its topics), 'deck_read' (convert, parse, say what it
-- teaches), 'placement' (order a student's new decks), 'deck' (KUs), 'question' (one question, V4), 'link_pass' (U7),
-- 'video' (one video for a KU at a level; target "ku_id|level"), 'preview' (uploaded pages),
-- 'question_bank' (three reviewed tiers for a KU). The worker claims them over HTTP (src/uploads.ts).
CREATE TABLE IF NOT EXISTS jobs (
  id          TEXT PRIMARY KEY,
  kind        TEXT NOT NULL CHECK (kind IN ('syllabus', 'deck_read', 'placement', 'deck', 'question', 'link_pass', 'video', 'preview', 'question_bank', 'misconception')),
  -- the syllabus upload, deck upload or deck it works on; a placement's student; a question's "ku_id|tier"
  target_id   TEXT NOT NULL,
  course_id   TEXT,
  status      TEXT NOT NULL CHECK (status IN ('queued', 'claimed', 'done', 'failed')),
  priority    INTEGER NOT NULL DEFAULT 0,
  attempts    INTEGER NOT NULL DEFAULT 0,
  claimed_at  INTEGER,
  created_at  INTEGER NOT NULL,
  finished_at INTEGER,
  error       TEXT
);
CREATE INDEX IF NOT EXISTS jobs_queue ON jobs (status, priority, created_at);
-- Questions written on demand (V4), saved for everyone in the course with the same slides. item_json: a core Item.
CREATE TABLE IF NOT EXISTS questions (
  id         TEXT PRIMARY KEY,
  course_id  TEXT NOT NULL REFERENCES courses (id) ON DELETE CASCADE,
  deck_id    TEXT NOT NULL REFERENCES decks (id),
  ku_id      TEXT NOT NULL,
  tier       TEXT NOT NULL CHECK (tier IN ('basic', 'applied', 'advanced')),
  item_json  TEXT NOT NULL,
  flags_json TEXT NOT NULL DEFAULT '[]',
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS questions_by_ku ON questions (course_id, ku_id, tier);
-- Videos students need (U18), one per course, KU, level, emphasis (plan/explanation-emphasis-plan.md) and tone
-- (plan/dialogue-tone-plan.md) so classmates at the same level, emphasis and tone share it. prereq_ids: the KU's prerequisites when its first video was requested, which
-- the video keeps (U8). Made by a 'video' job: the worker runs the video pipeline and the result lands in the videos table.
CREATE TABLE IF NOT EXISTS video_requests (
  course_id     TEXT NOT NULL REFERENCES courses (id) ON DELETE CASCADE,
  ku_id         TEXT NOT NULL,
  level         INTEGER NOT NULL CHECK (level IN (1, 2, 3)),
  lecture_n     INTEGER NOT NULL,
  prereq_ids    TEXT NOT NULL,
  first_user_id TEXT NOT NULL REFERENCES users (id),
  requested_at  INTEGER NOT NULL,
  status        TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'making', 'ready', 'failed')),
  emphasis      TEXT NOT NULL DEFAULT 'balanced' CHECK (emphasis IN ('intuition', 'balanced', 'formal')),
  tone          TEXT NOT NULL DEFAULT 'casual' CHECK (tone IN ('casual', 'academic')),
  PRIMARY KEY (course_id, ku_id, level, emphasis, tone)
);
-- Misconception clips students need (plan/engagement-feedback-implementation-plan.md, "Misconception clips"): a
-- checkpoint question answered wrong with "Certain". One per course, question and wrong option (clip_key "item_id|choice"),
-- shared by every student who makes that mistake. brief_json: the question, its options, the right and the chosen
-- option and the explanation, as the job needs them. Made by a 'misconception' job; the result lands in misconception_clips.
CREATE TABLE IF NOT EXISTS misconception_requests (
  course_id     TEXT NOT NULL REFERENCES courses (id) ON DELETE CASCADE,
  clip_key      TEXT NOT NULL,
  ku_id         TEXT NOT NULL,
  level         INTEGER NOT NULL CHECK (level IN (1, 2, 3)),
  brief_json    TEXT NOT NULL,
  first_user_id TEXT NOT NULL REFERENCES users (id),
  requested_at  INTEGER NOT NULL,
  status        TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'making', 'ready', 'failed')),
  PRIMARY KEY (course_id, clip_key)
);
-- A made misconception clip: a core Video without its urls, and the Items it carries (its checkpoint question is the
-- follow-up). Files under <files>/clips/<course>/<item>__<choice>/ (src/uploads.ts).
CREATE TABLE IF NOT EXISTS misconception_clips (
  course_id  TEXT NOT NULL REFERENCES courses (id) ON DELETE CASCADE,
  clip_key   TEXT NOT NULL,
  video_json TEXT NOT NULL,
  items_json TEXT NOT NULL,
  flags_json TEXT NOT NULL DEFAULT '[]',
  made_at    INTEGER NOT NULL,
  PRIMARY KEY (course_id, clip_key)
);
-- A made video, one per course, KU, level, emphasis and tone. video_json: a core Video without its urls (the server adds them
-- when it hands the course to a student); items_json: the Items it asks (checkpoint, next-session, prove-it). The files
-- (video.mp4, poster.jpg, captions.vtt) are on disk under <files>/videos/<course>/<ku>/L<level>/, or
-- L<level>-<emphasis>/ for an emphasis other than balanced, with -academic after for the academic tone (src/uploads.ts).
CREATE TABLE IF NOT EXISTS videos (
  course_id  TEXT NOT NULL REFERENCES courses (id) ON DELETE CASCADE,
  ku_id      TEXT NOT NULL,
  level      INTEGER NOT NULL CHECK (level IN (1, 2, 3)),
  video_json TEXT NOT NULL,
  items_json TEXT NOT NULL,
  flags_json TEXT NOT NULL DEFAULT '[]',
  made_at    INTEGER NOT NULL,
  emphasis   TEXT NOT NULL DEFAULT 'balanced' CHECK (emphasis IN ('intuition', 'balanced', 'formal')),
  tone       TEXT NOT NULL DEFAULT 'casual' CHECK (tone IN ('casual', 'academic')),
  PRIMARY KEY (course_id, ku_id, level, emphasis, tone)
);
`;

export function openDb(path: string): Db {
  if (path !== ":memory:") mkdirSync(dirname(path), { recursive: true });
  const db = new DatabaseSync(path);
  db.exec("PRAGMA journal_mode = WAL; PRAGMA foreign_keys = ON;");
  migrate(db);
  db.exec(SCHEMA);
  // a syllabus's failure is shown to the student until they have seen it (a student with courses can leave the screen)
  if (!columns(db, "syllabus_uploads").includes("seen")) db.exec("ALTER TABLE syllabus_uploads ADD COLUMN seen INTEGER NOT NULL DEFAULT 0");
  if (!columns(db, "login_links").includes("intent")) db.exec("ALTER TABLE login_links ADD COLUMN intent TEXT NOT NULL DEFAULT 'signin' CHECK (intent IN ('signin', 'signup'))");
  if (!columns(db, "users").includes("self_registered")) db.exec("ALTER TABLE users ADD COLUMN self_registered INTEGER NOT NULL DEFAULT 0");
  migrateStates(db);
  return db;
}

const columns = (db: Db, table: string) => (db.prepare(`PRAGMA table_info(${table})`).all() as { name: string }[]).map((c) => c.name);

/** Databases made before the 2026-10-21 revision (plan/slide-uploads-plan.md V1-V4) or the video job (participant-ready-plan.md S1) get its columns and job kinds. */
function migrate(db: Db): void {
  const tables = new Set((db.prepare("SELECT name FROM sqlite_master WHERE type = 'table'").all() as { name: string }[]).map((t) => t.name));
  if (tables.has("lectures") && !columns(db, "lectures").includes("position")) {
    db.exec("ALTER TABLE lectures ADD COLUMN position REAL; UPDATE lectures SET position = n;");
  }
  if (tables.has("courses") && !columns(db, "courses").includes("topics_json")) db.exec("ALTER TABLE courses ADD COLUMN topics_json TEXT NOT NULL DEFAULT '[]'");
  if (tables.has("decks") && !columns(db, "decks").includes("suggestion_json")) db.exec("ALTER TABLE decks ADD COLUMN suggestion_json TEXT");
  const jobs = db.prepare("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'jobs'").get() as { sql: string } | undefined;
  if (jobs && (!jobs.sql.includes("'preview'") || !jobs.sql.includes("'question_bank'") || !jobs.sql.includes("'misconception'"))) {
    // a CHECK constraint can't be altered: rebuild the table with the new kinds
    db.exec("SAVEPOINT preview_jobs");
    try {
      db.exec(`ALTER TABLE jobs RENAME TO jobs_before_preview; DROP INDEX IF EXISTS jobs_queue;`);
      db.exec(SCHEMA.slice(SCHEMA.indexOf("CREATE TABLE IF NOT EXISTS jobs"), SCHEMA.indexOf("CREATE INDEX IF NOT EXISTS jobs_queue")));
      db.exec("INSERT INTO jobs SELECT * FROM jobs_before_preview; DROP TABLE jobs_before_preview; RELEASE preview_jobs;");
    } catch (error) {
      db.exec("ROLLBACK TO preview_jobs; RELEASE preview_jobs");
      throw error;
    }
  }
  // the explanation emphasis (plan/explanation-emphasis-plan.md D5) joins the key of a video and its request; a primary
  // key can't be altered, so each table is rebuilt. Every video made before is balanced: that is what it was made as.
  // The tone (plan/dialogue-tone-plan.md) joins the key the same way; every video made before it is casual.
  // (SQLite's way to rebuild a table: foreign keys off while the rows are copied, so they are copied as they are)
  for (const table of ["video_requests", "videos"]) {
    if (!tables.has(table) || ["emphasis", "tone"].every((c) => columns(db, table).includes(c))) continue;
    const old = columns(db, table).join(", ");
    db.exec("PRAGMA foreign_keys = OFF");
    db.exec(`SAVEPOINT emphasis_${table}`);
    try {
      db.exec(`ALTER TABLE ${table} RENAME TO ${table}_before_emphasis`);
      const start = SCHEMA.indexOf(`CREATE TABLE IF NOT EXISTS ${table} (`);
      db.exec(SCHEMA.slice(start, SCHEMA.indexOf(");", start) + 2));
      db.exec(`INSERT INTO ${table} (${old}) SELECT ${old} FROM ${table}_before_emphasis; DROP TABLE ${table}_before_emphasis; RELEASE emphasis_${table};`);
    } catch (error) {
      db.exec(`ROLLBACK TO emphasis_${table}; RELEASE emphasis_${table}`);
      throw error;
    } finally {
      db.exec("PRAGMA foreign_keys = ON");
    }
  }
}
