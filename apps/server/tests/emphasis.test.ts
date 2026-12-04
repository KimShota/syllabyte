import { describe, expect, it } from "vitest";
import { work } from "./fakeWorker";
import { makeServer } from "./helpers";
import { annNeedingVideos, student } from "./scenarios";

/** The explanation emphasis for researchers (src/emphasis.ts; plan/explanation-emphasis-plan.md D2). */

const codeOf = (s: Awaited<ReturnType<typeof annNeedingVideos>>["s"], userId: string) =>
  (s.db.prepare("SELECT participant_code FROM users WHERE id = ?").get(userId) as { participant_code: string }).participant_code;

describe("the emphasis export", () => {
  it("lists each check's choice and each made video's emphasis, for researchers only", async () => {
    const { s, ann, annId, courseId } = await annNeedingVideos({}, "intuition");
    await ann.rpc("postConsent", true);
    await work(s, { kinds: ["video"] });
    await ann.rpc("getPlaylist"); // the student sees the videos: they are made for them
    const res = await s.signIn("researcher@nyu.edu", "researcher");
    expect((await ann.get("/api/research/emphasis.csv")).status).toBe(403);
    const csv = await (await res.get("/api/research/emphasis.csv")).text();
    const [head, ...rows] = csv.trim().split("\n");
    expect(head).toBe("row,participant_code,condition,course_id,lecture_n,sitting_id,ku_id,level,emphasis,chosen,changed_by_researcher,started_at,answered,finished_at,tone");
    const code = codeOf(s, annId);
    const sitting = rows.filter((r) => r.startsWith("sitting,"));
    expect(sitting).toHaveLength(1);
    expect(sitting[0]).toMatch(new RegExp(`^sitting,${code},[A-Z]*,${courseId},\\d+,lecture-\\d+,,,intuition,true,false,`));
    const videos = rows.filter((r) => r.startsWith("video,"));
    expect(videos.length).toBeGreaterThan(0);
    for (const v of videos) expect([v.split(",")[8], v.split(",").at(-1)]).toEqual(["intuition", "casual"]);
  });
});

describe("the researcher's override", () => {
  it("changes a started check's emphasis, keeps the change on the sitting, and only for videos not made yet", async () => {
    const { s, ann, annId, courseId } = await annNeedingVideos({}, "formal");
    const res = await s.signIn("researcher@nyu.edu", "researcher");
    const lecture_n = (await ann.json("/api/courses/mine")).course.lectures[0].n as number;
    const body = { participant_code: codeOf(s, annId), course_id: courseId, lecture_n, emphasis: "intuition" };
    expect((await ann.post("/api/research/emphasis", body)).status).toBe(403);
    const out = await res.post("/api/research/emphasis", body);
    expect(out.status).toBe(200);
    expect(await out.json()).toMatchObject({ from: "formal", to: "intuition" });
    const sit = await ann.rpc<any>(`getSitting`, `lecture-${lecture_n}`);
    expect(sit.emphasis).toBe("intuition");
    const saved = JSON.parse((s.db.prepare("SELECT json FROM course_state WHERE user_id = ? AND course_id = ?").get(annId, courseId) as { json: string }).json);
    expect(saved.sittings[`lecture-${lecture_n}`].emphasis_changes).toEqual([{ from: "formal", to: "intuition", at: expect.any(Number), by: "researcher" }]);
    // the lecture's videos are asked for in the new emphasis at once (none was made yet)
    expect(s.courses.videoRequests(courseId).filter((r) => r.emphasis === "intuition")).toHaveLength(2);
  });

  it("refuses an unknown emphasis, participant or check", async () => {
    const { s, annId, courseId } = await annNeedingVideos();
    const res = await s.signIn("researcher@nyu.edu", "researcher");
    const base = { participant_code: codeOf(s, annId), course_id: courseId, lecture_n: 1, emphasis: "formal" };
    expect((await res.post("/api/research/emphasis", { ...base, emphasis: "loud" })).status).toBe(400);
    expect((await res.post("/api/research/emphasis", { ...base, lecture_n: "1" })).status).toBe(400);
    expect((await res.post("/api/research/emphasis", { ...base, participant_code: "NOPE" })).status).toBe(404);
    expect((await res.post("/api/research/emphasis", { ...base, lecture_n: 99 })).status).toBe(404);
  });
});

describe("switched off (SYLLABYTE_EXPLANATION_EMPHASIS=off, as Courses config)", () => {
  const off = { config: { explanation_emphasis: false } };

  it("opens no picker, refuses a choice over the wire, and asks for balanced videos", async () => {
    const { s, ann, courseId } = await annNeedingVideos(off);
    const first = `lecture-${(await ann.json("/api/courses/mine")).course.lectures[0].n}`;
    const sit = await ann.rpc<any>("getSitting", first);
    expect([sit.emphasis, sit.emphasis_open]).toEqual([null, false]);
    const res = await ann.post("/api/rpc/setSittingEmphasis", { args: [first, "formal"] });
    expect(res.status).toBe(400);
    expect(await res.json()).toMatchObject({ error: expect.stringMatching(/switched off/) });
    const asked = s.courses.videoRequests(courseId);
    expect(asked.length).toBeGreaterThan(0);
    for (const r of asked) expect(r.emphasis).toBe("balanced");
  });

  it("keeps a choice made before it was switched off: the lecture's videos follow it", async () => {
    const on = await annNeedingVideos({}, "formal");
    // the same database, now served with the picker switched off
    const again = makeServer({ db: on.s.db, ...off });
    const ann = await student(again, "ann@nyu.edu");
    const first = `lecture-${(await ann.json("/api/courses/mine")).course.lectures[0].n}`;
    const sit = await ann.rpc<any>("getSitting", first);
    expect([sit.emphasis, sit.emphasis_open]).toEqual(["formal", false]);
    for (const r of again.courses.videoRequests(on.courseId)) expect(r.emphasis).toBe("formal");
  });

  it("is on by default: a new check opens the picker", async () => {
    const { ann } = await annNeedingVideos({}, undefined);
    const lecture2 = (await ann.json("/api/courses/mine")).course.lectures[1]?.n;
    expect(lecture2).toBeDefined();
    expect((await ann.rpc<any>("getSitting", `lecture-${lecture2}`)).emphasis_open).toBe(true);
  });
});
