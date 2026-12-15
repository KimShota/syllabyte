// The study timeline, from the server's command line. Moves one student's clock forward (never back) so the later
// lecture checks can be tried without waiting weeks. Find a student's code with `npm run facilitator -- list`.
//   npm run facilitator -- list
//   npm run facilitator -- show S-ABCDE
//   npm run facilitator -- advance S-ABCDE 7          (days)
//   npm run facilitator -- reset S-ABCDE              (test accounts only: recorded times would go backwards)
// Lectures open when the one before is complete (packages/core/src/logic/unlock.ts). For a student who is stuck:
//   npm run facilitator -- lectures S-ABCDE           (what each lecture still needs)
//   npm run facilitator -- unlock S-ABCDE "reason"    (opens the next lecture; the reason is kept with their record)
import { advanceClock, getClock, resetClock } from "../src/clock";
import { Courses } from "../src/courses";
import { openDb } from "../src/db";
import { StateRunner } from "../src/runner";
import { standings, unlockLecture } from "../src/unlock";

const db = openDb(process.env.SYLLABYTE_DB ?? "data/syllabyte.db");
const [cmd, code, arg] = process.argv.slice(2);

function usage(): never {
  console.error("usage: npm run facilitator -- list | show <code> | advance <code> <days> | reset <code> | lectures <code> | unlock <code> <reason>");
  process.exit(1);
}

if (cmd === "list") {
  const rows = db.prepare("SELECT participant_code, created_at FROM users WHERE id != 'u-deleted' ORDER BY created_at").all() as { participant_code: string; created_at: number }[];
  for (const r of rows) console.log(`${r.participant_code}  clock +${getClock(db, r.participant_code)?.offset_days ?? 0} days  first signed in ${new Date(r.created_at).toISOString().slice(0, 10)}`);
  console.log(`${rows.length} participants`);
  process.exit(0);
}
if (!cmd || !code) usage();

if (cmd === "lectures" || cmd === "unlock") {
  const off = (name: string) => ["off", "0", "false", "no"].includes((process.env[name] ?? "").trim().toLowerCase());
  const courses = new Courses(db, Date.now, { ...(off("SYLLABYTE_UNLOCK") ? { unlock_by_completion: false } : {}), ...(off("SYLLABYTE_UNLOCK_QUIZZES") ? { unlock_requires_quizzes: false } : {}) });
  const runner = new StateRunner(db, { courseFor: (id) => courses.fixturesFor(id), courseIdOf: (id) => courses.courseOf(id) });
  try {
    if (cmd === "unlock") {
      const r = await unlockLecture(db, courses, runner, code, arg ?? "");
      console.log(`${code}: lecture ${r.opened} is open. Counted as complete: ${r.passed_over.join(", ") || "none"}. Reason kept: ${r.reason}`);
    }
    for (const l of await standings(db, courses, runner, code)) {
      const left = [
        l.check_done ? "" : "pre-check", l.check_done && l.being_made.length ? `${l.being_made.length} videos being made` : "", l.failed.length ? `${l.failed.length} videos failed` : "",
        l.unwatched.length ? `${l.unwatched.length} videos to watch` : "", l.unanswered.length ? `quiz to answer in: ${l.unanswered.join(", ")}` : "",
      ].filter(Boolean);
      const state = l.record?.completed_by ? "passed over by a researcher" : l.record?.completed_at ? "complete" : l.open ? "open" : "locked";
      console.log(`  ${l.lecture_n}. ${l.title}: ${state}${!l.record?.completed_at && l.open && left.length ? ` (${left.join("; ")})` : ""}`);
    }
  } catch (e) {
    console.error((e as Error).message);
    process.exit(1);
  }
  process.exit(0);
}

let out;
try {
  out =
    cmd === "show" ? getClock(db, code)
    : cmd === "advance" ? advanceClock(db, code, Number(arg))
    : cmd === "reset" ? resetClock(db, code)
    : usage();
} catch (e) {
  console.error((e as Error).message);
  process.exit(1);
}
if (!out) {
  console.error(`no participant ${code}`);
  process.exit(1);
}
console.log(`${out.participant_code}: clock is ${out.offset_days} days ahead of real time`);
