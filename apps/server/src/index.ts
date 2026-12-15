import { serve } from "@hono/node-server";
import { randomBytes } from "node:crypto";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { createApp } from "./app";
import { Auth } from "./auth";
import { Courses } from "./courses";
import { openDb } from "./db";
import { consoleMailer, resendMailer } from "./mail";
import { StateRunner } from "./runner";
import { DEFAULT_CAPS, Uploads } from "./uploads";

const localEnv = fileURLToPath(new URL("../.env", import.meta.url));
if (existsSync(localEnv)) process.loadEnvFile(localEnv);
const production = process.env.NODE_ENV === "production";
const secret = process.env.SYLLABYTE_SECRET ?? (production ? "" : randomBytes(16).toString("hex"));
if (!secret) {
  console.error("SYLLABYTE_SECRET is required in production (any long random string; it signs the sign-in codes).");
  process.exit(1);
}
const resendKey = process.env.RESEND_API_KEY;
if (production && !resendKey) {
  console.error("RESEND_API_KEY is required in production: sign-in links are emailed.");
  process.exit(1);
}
const publicBase = process.env.SYLLABYTE_PUBLIC_URL;
if (production && (!publicBase || new URL(publicBase).protocol !== "https:")) {
  console.error("SYLLABYTE_PUBLIC_URL must be the HTTPS API address in production.");
  process.exit(1);
}

const db = openDb(process.env.SYLLABYTE_DB ?? "data/syllabyte.db");
const mailer = resendKey ? resendMailer(resendKey, process.env.MAIL_FROM ?? "SyllaByte <signin@syllabyte.app>") : consoleMailer;
const semesterStart = process.env.SYLLABYTE_SEMESTER_START ? new Date(process.env.SYLLABYTE_SEMESTER_START).getTime() : undefined;
const auth = new Auth(db, mailer, secret);
// the password sign-in for Apple's App Review (Auth.enableReviewLogin): on only when both settings are given
const reviewEmail = process.env.SYLLABYTE_REVIEW_EMAIL, reviewPassword = process.env.SYLLABYTE_REVIEW_PASSWORD;
if (reviewEmail || reviewPassword) {
  try {
    auth.enableReviewLogin(reviewEmail ?? "", reviewPassword ?? "");
    console.log(`App Review sign-in is on for ${reviewEmail}.`);
  } catch (error) {
    console.error((error as Error).message);
    process.exit(1);
  }
}
// SYLLABYTE_EXPLANATION_EMPHASIS=off (also 0, false, no): students are not asked how a lecture's videos should explain
// things (plan/explanation-emphasis-plan.md); a lecture with no choice makes balanced videos, choices already made are
// kept. Read at start: restart the server to change it.
const switchedOff = (name: string) => ["off", "0", "false", "no"].includes((process.env[name] ?? "").trim().toLowerCase());
const emphasisOff = switchedOff("SYLLABYTE_EXPLANATION_EMPHASIS");
if (emphasisOff) console.log("Explanation emphasis is off: no picker before a check.");
// SYLLABYTE_DIALOGUE_TONE=off (also 0, false, no): the profile's "How should the characters speak?" setting is hidden
// and a new choice refused (plan/dialogue-tone-plan.md); a student's earlier choice is kept. Restart to change it.
const toneOff = switchedOff("SYLLABYTE_DIALOGUE_TONE");
if (toneOff) console.log("Dialogue tone is off: students can't choose how the characters speak.");
// A lecture opens when the one before it is complete (packages/core/src/logic/unlock.ts). SYLLABYTE_UNLOCK_QUIZZES=off: the
// quiz inside each video no longer has to be answered for that. SYLLABYTE_UNLOCK=off: back to one lecture per calendar week.
const unlockOff = switchedOff("SYLLABYTE_UNLOCK");
const unlockQuizzesOff = switchedOff("SYLLABYTE_UNLOCK_QUIZZES");
console.log(unlockOff ? "Lectures open by calendar week." : `Lectures open when the one before is complete (in-video quizzes ${unlockQuizzesOff ? "not " : ""}required).`);
const courses = new Courses(db, Date.now, { ...(unlockOff ? { unlock_by_completion: false } : {}), ...(unlockQuizzesOff ? { unlock_requires_quizzes: false } : {}), ...(emphasisOff ? { explanation_emphasis: false } : {}), ...(toneOff ? { dialogue_tone: false } : {}) });
// U16's caps; the researcher can raise them
const cap = (name: string, fallback: number) => (process.env[name] ? Number(process.env[name]) : fallback);
const caps = {
  decksPerCourse: cap("SYLLABYTE_DECKS_PER_COURSE", DEFAULT_CAPS.decksPerCourse),
  maxFileBytes: cap("SYLLABYTE_MAX_FILE_MB", DEFAULT_CAPS.maxFileBytes / 1024 / 1024) * 1024 * 1024,
  newDecksPerDay: cap("SYLLABYTE_NEW_DECKS_PER_DAY", DEFAULT_CAPS.newDecksPerDay),
  coursesPerStudent: cap("SYLLABYTE_COURSES_PER_STUDENT", DEFAULT_CAPS.coursesPerStudent),
};
const uploads = new Uploads(db, courses, process.env.SYLLABYTE_FILES ?? "data/files", caps);
const runner = new StateRunner(db, { semesterStart, courseFor: (id) => courses.fixturesFor(id), courseIdOf: (id) => courses.courseOf(id),
    after: (id, state) => courses.recordNeeds(id, state),
    needs: (id, needs, lectures) => uploads.requestQuestions(id, needs, lectures),
  });
const app = createApp({ db, auth, runner, courses, uploads, workerToken: process.env.SYLLABYTE_WORKER_TOKEN, corsOrigin: process.env.SYLLABYTE_CORS_ORIGIN,
  emailLinks: { publicBase, redirectUrls: process.env.SYLLABYTE_AUTH_REDIRECT_URLS?.split(",").map((s) => s.trim()).filter(Boolean), allowExpoGo: !production },
});

const port = Number(process.env.PORT ?? 8788);
serve({ fetch: app.fetch, port, hostname: "0.0.0.0" }, () => console.log(`SyllaByte server on http://0.0.0.0:${port}`));
