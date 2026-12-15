import { describe, expect, it } from "vitest";
import type { CourseConfig } from "@syllabyte/core/types";
import { advanceClock } from "../src/clock";
import { StateRunner } from "../src/runner";
import { NO_COURSE, StateStore } from "../src/state";
import { standings, unlockLecture } from "../src/unlock";
import { work, type Job } from "./fakeWorker";
import { makeServer } from "./helpers";
import { multipart, student, type Server } from "./scenarios";

/**
 * A lecture opens when the one before it is complete (packages/core/src/logic/unlock.ts): its check finished, every
 * available video watched, the quiz in each answered. Run through the server, as a phone and the worker would.
 */

type Who = Awaited<ReturnType<typeof student>>;
type Check = { sitting_id: string; lecture_n: number; questions_ready: unknown } | null;

const SYLLABUS = "Syllabus of a course";
const deck = (title: string, order: number) => ({ name: `${title}.pdf`, text: `${title}\norder ${order}\nmore of ${title}` });

async function join(s: Server, email: string) {
  const who = await student(s, email);
  await multipart(who, "/api/courses", "syllabus", [{ name: "syllabus.pdf", text: SYLLABUS }]);
  await work(s, { kinds: ["syllabus"] });
  const id = (await who.json("/api/courses/mine")).course.id as string;
  return { who, courseId: id };
}

async function course(decks: { name: string; text: string }[], config?: Partial<CourseConfig>) {
  const s = makeServer({ config });
  const { who: ann, courseId } = await join(s, "ann@nyu.edu");
  await add(s, ann, courseId, decks);
  return { s, ann, courseId };
}

async function add(s: Server, who: Who, courseId: string, decks: { name: string; text: string }[]) {
  expect(await multipart(who, `/api/courses/${courseId}/slides`, "files", decks)).toBe(200);
  await work(s, { kinds: ["deck_read", "placement", "deck", "link_pass"] });
}

const check = async (who: Who) => (await who.rpc<{ precheck: Check }>("getPlaylist")).precheck;
const due = async (who: Who) => (await check(who))?.lecture_n ?? null;

async function sit(s: Server, who: Who, n: number, finish = true) {
  const id = `lecture-${n}`;
  for (let guard = 0; guard < 40; guard++) {
    const v = await who.rpc<any>("getSitting", id);
    if (v.preparing === "writing") {
      if (!(await work(s, { kinds: ["question_bank", "question"] })).length) throw new Error(`${id} waits for nothing`);
      continue;
    }
    if (!v.current) break;
    await who.rpc("answerSitting", id, v.current.item.id, v.current.item.correct_index, 1000);
  }
  if (finish) await who.rpc("finishSitting", id);
}

const makeVideos = (s: Server) => work(s, { kinds: ["video"] });
const playable = async (who: Who, n: number): Promise<string[]> =>
  (await who.rpc<any>("getCourseMap")).lectures.find((l: any) => l.lecture.n === n).rows.filter((r: any) => r.video).map((r: any) => r.ku.id);
const watch = (who: Who, ku: string) => who.rpc("markWatched", ku);
const answer = (who: Who, ku: string, choice = 0) => who.rpc("postCheckpointAnswer", { videoId: ku, choice, confidence: "pretty", hintUsed: false, latencyMs: 900 });

async function study(who: Who, n: number) {
  for (const ku of await playable(who, n)) {
    await watch(who, ku);
    await answer(who, ku);
  }
}
async function complete(s: Server, who: Who, n: number) {
  await sit(s, who, n);
  await makeVideos(s);
  await study(who, n);
}

const userId = (s: Server, email = "ann@nyu.edu") => (s.db.prepare("SELECT id FROM users WHERE email = ?").get(email) as { id: string }).id;
const code = (s: Server, email = "ann@nyu.edu") => (s.db.prepare("SELECT participant_code AS c FROM users WHERE email = ?").get(email) as { c: string }).c;
const record = (s: Server, email = "ann@nyu.edu") => (new StateStore(s.db).course(userId(s, email), s.courses.courseOf(userId(s, email)) ?? NO_COURSE) as any)?.lecture_progress ?? {};
const runnerOf = (s: Server) => new StateRunner(s.db, { courseFor: (id) => s.courses.fixturesFor(id), courseIdOf: (id) => s.courses.courseOf(id) });

async function failVideo(s: Server) {
  let ku = "";
  for (let i = 0; i < 2; i++) {
    const { job } = (await (await s.worker.post("/api/worker/claim", { kinds: ["video"] })).json()) as { job: Job };
    if (ku) expect(job.payload.ku.id).toBe(ku);
    ku = job.payload.ku.id;
    await s.worker.post(`/api/worker/jobs/${job.id}/fail`, { error: "render crashed" });
  }
  return ku;
}

describe("the next lecture opens when this one is complete", () => {
  it("needs the check, then every video, then the quiz in each, and nothing else", async () => {
    const { s, ann } = await course([deck("Second topic", 2), deck("First topic", 1)]);
    expect((await ann.json("/api/courses/mine")).course.lectures.map((l: any) => l.title)).toEqual(["First topic", "Second topic"]);
    expect(await due(ann)).toBe(1);
    await sit(s, ann, 1);
    expect(await due(ann)).toBeNull(); // videos still being made
    await makeVideos(s);
    const [a, b] = await playable(ann, 1);
    await watch(ann, a);
    await answer(ann, a);
    await watch(ann, b);
    expect(await due(ann)).toBeNull(); // one quiz left
    await answer(ann, b, 2); // wrong counts as answered
    expect(await due(ann)).toBe(2);
    expect(record(s)[1]).toMatchObject({ opened_at: expect.any(Number), completed_at: expect.any(Number) });
    expect(record(s)[2]).toEqual({ opened_at: expect.any(Number) });
  });

  it("does not take a skipped quiz as answered, and asks it again so the student can go back", async () => {
    const { s, ann } = await course([deck("First topic", 1), deck("Second topic", 2)]);
    await sit(s, ann, 1);
    await makeVideos(s);
    const [a, b] = await playable(ann, 1);
    await watch(ann, a);
    await answer(ann, a);
    await watch(ann, b);
    await ann.rpc("skipCheckpoint", b);
    expect(await due(ann)).toBeNull();
    expect((await ann.rpc<any>("getVariant", b)).checkpoint_answered).toBe(false); // the player asks it again
    await answer(ann, b);
    expect(await due(ann)).toBe(2);
  });

  it("ignores the calendar: weeks neither open the next lecture nor take this one's check away", async () => {
    const { s, ann } = await course([deck("First topic", 1), deck("Second topic", 2), deck("Third topic", 3)]);
    expect(await due(ann)).toBe(1);
    advanceClock(s.db, code(s), 15);
    expect(await due(ann)).toBe(1);
    await complete(s, ann, 1);
    expect(await due(ann)).toBe(2); // the same day
    advanceClock(s.db, code(s), 30);
    expect(await due(ann)).toBe(2);
  });

  it("goes through a course of any length in one sitting, in teaching order", async () => {
    const decks = [4, 2, 6, 1, 5, 3].map((n) => deck(`Topic ${n}`, n));
    const { s, ann } = await course(decks);
    for (let n = 1; n <= 6; n++) {
      expect(await due(ann)).toBe(n);
      await complete(s, ann, n);
    }
    expect(await due(ann)).toBeNull();
    expect(Object.values(record(s)).every((r: any) => r.completed_at)).toBe(true);
  });

  it("refuses answers to a check that isn't open, and shows none of its questions", async () => {
    const { s, ann } = await course([deck("First topic", 1), deck("Second topic", 2)]);
    await ann.rpc("getPlaylist");
    await ann.rpc("getSitting", "lecture-2");
    await work(s, { kinds: ["question_bank"] });
    expect((await ann.rpc<any>("getSitting", "lecture-2")).current).toBeNull();
    await expect(ann.rpc("answerSitting", "lecture-2", "any", 0, 1)).rejects.toThrow();
    await expect(ann.rpc("setSittingEmphasis", "lecture-2", "formal")).rejects.toThrow();
  });
});

describe("videos that can't be watched", () => {
  it("passes over one that failed for good, and keeps the next lecture open when it is made after all", async () => {
    const { s, ann } = await course([deck("First topic", 1), deck("Second topic", 2)]);
    await sit(s, ann, 1);
    const bad = await failVideo(s);
    await makeVideos(s);
    expect(await playable(ann, 1)).not.toContain(bad);
    await study(ann, 1);
    expect(await due(ann)).toBe(2);
    const job = s.db.prepare("SELECT id FROM jobs WHERE kind = 'video' AND status = 'failed'").get() as { id: string };
    s.uploads.retry(job.id);
    expect(await due(ann)).toBe(2);
    await makeVideos(s);
    expect(await playable(ann, 1)).toContain(bad);
    expect(await due(ann)).toBe(2);
  });

  it("waits when every video failed (an outage), instead of passing over the whole lecture", async () => {
    const { s, ann } = await course([deck("First topic", 1), deck("Second topic", 2)]);
    await sit(s, ann, 1);
    await failVideo(s);
    await failVideo(s);
    expect(await due(ann)).toBeNull();
    expect(record(s)[2]).toBeUndefined();
  });
});

describe("classmates in one course", () => {
  it("keeps a lecture's videos, made for a classmate, out of sight until the lecture opens", async () => {
    const { s, ann } = await course([deck("First topic", 1), deck("Second topic", 2)]);
    const { who: bob } = await join(s, "bob@nyu.edu");
    await complete(s, ann, 1);
    await sit(s, ann, 2);
    await makeVideos(s);
    expect(await playable(ann, 2)).toHaveLength(2);
    // every level of them exists, so one is at whatever level Bob is given
    const rows = s.db.prepare("SELECT * FROM videos WHERE ku_id LIKE 'ku-second%'").all() as any[];
    for (const r of rows) for (const level of [1, 2, 3]) {
      const cols = Object.keys(r);
      s.db.prepare(`INSERT OR IGNORE INTO videos (${cols.join(",")}) VALUES (${cols.map(() => "?").join(",")})`).run(...cols.map((c) => (c === "level" ? level : r[c])));
    }
    await sit(s, bob, 1);
    expect(await playable(bob, 2)).toEqual([]);
    await study(bob, 1);
    expect(await due(bob)).toBe(2);
    expect(await playable(bob, 2)).toHaveLength(2);
    expect(await due(ann)).toBeNull();
  });
});

describe("slides of any kind, at any time", () => {
  async function emptyDeck(s: Server) {
    const { job } = (await (await s.worker.post("/api/worker/claim", { kinds: ["deck"] })).json()) as { job: Job };
    expect((await s.worker.post(`/api/worker/jobs/${job.id}/result`, { result: { kus: [], items: [] } })).status).toBe(200);
  }

  it("passes over a deck with nothing to teach, first or in between", async () => {
    const s = makeServer();
    const { who: ann, courseId } = await join(s, "ann@nyu.edu");
    await multipart(ann, `/api/courses/${courseId}/slides`, "files", [deck("Welcome", 1), deck("Real topic", 2), deck("Midterm review", 3), deck("Last topic", 4)]);
    await work(s, { kinds: ["deck_read", "placement"] });
    await emptyDeck(s);
    await work(s, { kinds: ["deck"], until: 1 });
    await emptyDeck(s);
    await work(s, { kinds: ["deck"] });
    expect(await due(ann)).toBe(2);
    await complete(s, ann, 2);
    expect(await due(ann)).toBe(4);
  });

  it("waits for a lecture whose slides are still being analyzed instead of opening a later one", async () => {
    const s = makeServer();
    const { who: ann, courseId } = await join(s, "ann@nyu.edu");
    await multipart(ann, `/api/courses/${courseId}/slides`, "files", [deck("First topic", 1), deck("Second topic", 2)]);
    await work(s, { kinds: ["deck_read", "placement"] });
    expect(await due(ann)).toBeNull();
    expect(record(s)).toEqual({});
    await work(s, { kinds: ["deck"], until: 1 });
    await complete(s, ann, 1);
    expect(await due(ann)).toBeNull(); // the second is not analyzed yet
    await work(s, { kinds: ["deck"] });
    expect(await due(ann)).toBe(2);
  });

  it("passes over slides that could not be read, but waits for them while they are read again", async () => {
    const s = makeServer();
    const { who: ann, courseId } = await join(s, "ann@nyu.edu");
    await multipart(ann, `/api/courses/${courseId}/slides`, "files", [deck("First topic", 1), deck("Second topic", 2), deck("Third topic", 3)]);
    await work(s, { kinds: ["deck_read", "placement"] });
    await work(s, { kinds: ["deck"], until: 1 });
    let failed = "";
    for (let i = 0; i < 2; i++) {
      const { job } = (await (await s.worker.post("/api/worker/claim", { kinds: ["deck"] })).json()) as { job: Job };
      failed = job.id;
      await s.worker.post(`/api/worker/jobs/${job.id}/fail`, { error: "crashed" });
    }
    await work(s, { kinds: ["deck"] }); // the third is ready, the second failed
    await sit(s, ann, 1);
    await makeVideos(s);
    s.uploads.retry(failed);
    await study(ann, 1);
    expect(await due(ann)).toBeNull();
    await s.worker.post("/api/worker/claim", { kinds: ["deck"] });
    await s.worker.post(`/api/worker/jobs/${failed}/fail`, { error: "crashed" });
    await s.worker.post("/api/worker/claim", { kinds: ["deck"] });
    await s.worker.post(`/api/worker/jobs/${failed}/fail`, { error: "crashed" });
    expect(await due(ann)).toBe(3);
  });

  it("opens a lecture added after the student finished everything", async () => {
    const { s, ann, courseId } = await course([deck("First topic", 1)]);
    await complete(s, ann, 1);
    expect(await due(ann)).toBeNull();
    await add(s, ann, courseId, [deck("Second topic", 2)]);
    expect(await due(ann)).toBe(2);
  });

  it("locks nothing already open when earlier slides are added, and asks for them before anything further", async () => {
    const { s, ann, courseId } = await course([deck("Middle topic", 5), deck("Last topic", 9)]);
    await sit(s, ann, 1);
    await makeVideos(s);
    await add(s, ann, courseId, [deck("Early topic", 1)]);
    const lectures = (await ann.json("/api/courses/mine")).course.lectures;
    expect(lectures.map((l: any) => l.title)).toEqual(["Early topic", "Middle topic", "Last topic"]);
    const early = lectures[0].n;
    expect(await due(ann)).toBeNull(); // still on the middle topic
    expect(await playable(ann, 1)).toHaveLength(2);
    await study(ann, 1);
    expect(await due(ann)).toBe(early);
    await complete(s, ann, early);
    expect(await due(ann)).toBe(2);
  });
});

describe("the next check's questions", () => {
  it("are written while the student is on this lecture, once its videos are made", async () => {
    const { s, ann } = await course([deck("First topic", 1), deck("Second topic", 2)]);
    await sit(s, ann, 1);
    const banks = () => (s.db.prepare("SELECT COUNT(*) AS n FROM jobs WHERE kind = 'question_bank' AND target_id LIKE 'ku-second%'").get() as { n: number }).n;
    await ann.rpc("getPlaylist");
    expect(banks()).toBe(0);
    await makeVideos(s);
    await ann.rpc("getPlaylist");
    expect(banks()).toBe(2);
    await work(s, { kinds: ["question_bank"] });
    await study(ann, 1);
    expect(await check(ann)).toMatchObject({ lecture_n: 2, questions_ready: null }); // no wait
  });
});

describe("a check the app never closed", () => {
  it("is closed after a while, so a phone killed on the last question does not lock the course", async () => {
    const { s, ann } = await course([deck("First topic", 1), deck("Second topic", 2)]);
    await sit(s, ann, 1, false);
    await ann.rpc("getPlaylist");
    expect((await ann.rpc<any>("getSittingReview", "lecture-1"))).toBeNull();
    advanceClock(s.db, code(s), 0.01);
    await makeVideos(s);
    await ann.rpc("getPlaylist");
    expect((await ann.rpc<any>("getSittingReview", "lecture-1"))).not.toBeNull();
    await makeVideos(s);
    await study(ann, 1);
    expect(await due(ann)).toBe(2);
  });
});

describe("a student from before the rule", () => {
  it("keeps the lecture the calendar opened, then goes back to the one it passed over", async () => {
    const { s, ann, courseId } = await course([deck("First topic", 1), deck("Second topic", 2), deck("Third topic", 3)]);
    // as the calendar left them: lecture 2's check done in week 2, lecture 1's never taken
    await complete(s, ann, 1);
    await sit(s, ann, 2);
    const row = s.db.prepare("SELECT json FROM course_state WHERE user_id = ? AND course_id = ?").get(userId(s), courseId) as { json: string };
    const doc = JSON.parse(row.json);
    delete doc.lecture_progress;
    delete doc.sittings["lecture-1"];
    doc.watched = {};
    s.db.prepare("UPDATE course_state SET json = ? WHERE user_id = ? AND course_id = ?").run(JSON.stringify(doc), userId(s), courseId);
    await makeVideos(s);
    expect(await due(ann)).toBeNull();
    await study(ann, 2);
    expect(await due(ann)).toBe(1);
  });
});

describe("a researcher helping a student who is stuck", () => {
  it("sees what is left, opens the next lecture for that student only, and the record says so", async () => {
    const { s, ann } = await course([deck("First topic", 1), deck("Second topic", 2), deck("Third topic", 3)]);
    const { who: bob } = await join(s, "bob@nyu.edu");
    await sit(s, ann, 1);
    await makeVideos(s);
    const [a] = await playable(ann, 1);
    await watch(ann, a);
    const before = await standings(s.db, s.courses, runnerOf(s), code(s));
    expect(before[0]).toMatchObject({ open: true, check_done: true, unwatched: [expect.any(String)], unanswered: [a], complete: false });
    expect(before[1].open).toBe(false);

    expect(() => unlockLecture(s.db, s.courses, runnerOf(s), code(s), " ")).toThrow(/reason/);
    const r = await unlockLecture(s.db, s.courses, runnerOf(s), code(s), "video would not play");
    expect(r).toMatchObject({ opened: 2, passed_over: [1] });
    expect(record(s)[1].completed_by).toEqual({ by: "researcher", reason: "video would not play" });
    expect(await due(ann)).toBe(2);
    expect(await playable(ann, 1)).toHaveLength(2); // what was open stays
    expect(await due(bob)).toBe(1);

    await complete(s, ann, 2);
    expect(await due(ann)).toBe(3); // the unfinished first lecture holds nothing back
    expect(record(s)[2].completed_by).toBeUndefined();
  });

  it("is not something a student's app can do", async () => {
    const { ann } = await course([deck("First topic", 1), deck("Second topic", 2)]);
    for (const m of ["unlockLectureAsResearcher", "syncLectureUnlocks", "lectureStandings"]) await expect(ann.rpc(m, "please")).rejects.toThrow();
  });
});

describe("the switches", () => {
  it("SYLLABYTE_UNLOCK_QUIZZES=off: a skipped quiz holds nothing back", async () => {
    const { s, ann } = await course([deck("First topic", 1), deck("Second topic", 2)], { unlock_requires_quizzes: false });
    await sit(s, ann, 1);
    await makeVideos(s);
    const [a, b] = await playable(ann, 1);
    await watch(ann, a);
    expect(await due(ann)).toBeNull();
    await watch(ann, b);
    expect(await due(ann)).toBe(2);
  });

  it("SYLLABYTE_UNLOCK=off: one lecture per calendar week, as before", async () => {
    const { s, ann } = await course([deck("First topic", 1), deck("Second topic", 2)], { unlock_by_completion: false });
    expect(await due(ann)).toBe(1);
    advanceClock(s.db, code(s), 7);
    expect(await due(ann)).toBe(2);
  });
});
