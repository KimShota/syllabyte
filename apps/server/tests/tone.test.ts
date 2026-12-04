import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { describe, expect, it } from "vitest";
import { openDb } from "../src/db";
import { parseVariant, parseVideoKey, videoKey, videoVariant } from "../src/uploads";
import { work } from "./fakeWorker";
import { makeServer } from "./helpers";
import { annNeedingVideos, student } from "./scenarios";

/** How the videos' characters talk: casual or academic (plan/dialogue-tone-plan.md). */

const stateOf = (s: Awaited<ReturnType<typeof annNeedingVideos>>["s"], userId: string, courseId: string) =>
  JSON.parse((s.db.prepare("SELECT json FROM course_state WHERE user_id = ? AND course_id = ?").get(userId, courseId) as { json: string }).json);

describe("the dialogue tone", () => {
  it("keeps casual ids and folders as they were, and spells academic ones after the emphasis", () => {
    expect(videoKey("ku-a", 2)).toBe("ku-a|2");
    expect(videoKey("ku-a", 2, "formal")).toBe("ku-a|2|formal");
    expect(videoKey("ku-a", 2, "balanced", "academic")).toBe("ku-a|2|balanced|academic");
    expect(parseVideoKey("ku-a|2|balanced|academic")).toEqual({ kuId: "ku-a", level: 2, emphasis: "balanced", tone: "academic" });
    expect(parseVideoKey("ku-a|3|formal|academic")).toEqual({ kuId: "ku-a", level: 3, emphasis: "formal", tone: "academic" });
    expect([videoVariant(2), videoVariant(2, "formal"), videoVariant(2, "balanced", "academic"), videoVariant(1, "intuition", "academic")])
      .toEqual(["L2", "L2-formal", "L2-academic", "L1-intuition-academic"]);
    expect(parseVariant("2-formal-academic")).toEqual({ level: 2, emphasis: "formal", tone: "academic" });
    expect(parseVariant("2")).toEqual({ level: 2, emphasis: "balanced", tone: "casual" });
    // only the one spelling of each variant
    for (const bad of ["2-balanced", "2-casual", "2-academic-formal", "2-loud", "x"]) expect(parseVariant(bad)).toBeNull();
  });

  it("makes, stores and hands over an academic video under its own key, folder and link", async () => {
    const { s, annId, courseId } = await annNeedingVideos({}, undefined, "academic");
    expect(s.courses.videoRequests(courseId).map((r) => [r.emphasis, r.tone])).toEqual([["balanced", "academic"], ["balanced", "academic"]]);
    const done = await work(s, { kinds: ["video"] });
    expect(done.map((j) => j.payload.tone)).toEqual(["academic", "academic"]);
    const target = (s.db.prepare("SELECT target_id FROM jobs WHERE id = ?").get(done[0].id) as { target_id: string }).target_id;
    expect(target).toBe(`${done[0].payload.ku.id}|${done[0].payload.level}|balanced|academic`);
    expect(s.courses.videoRequests(courseId).map((r) => r.status)).toEqual(["ready", "ready"]);
    const fx = s.courses.fixturesFor(annId)!;
    expect(fx.videos).toHaveLength(2);
    expect(fx.videos[0].video_url).toMatch(new RegExp(`^/api/media/${courseId}/${fx.videos[0].ku_id}/${fx.videos[0].file_level}-academic/video\\.mp4\\?e=`));
    expect((await s.app.request(fx.videos[0].video_url)).status).toBe(200);
    expect(s.uploads.videoFile(courseId, fx.videos[0].ku_id, fx.videos[0].file_level, "video.mp4")).toBeNull(); // no casual one was made
  });

  it("sends a casual job as before: no tone in its id, casual in its payload", async () => {
    const { s } = await annNeedingVideos();
    const done = await work(s, { kinds: ["video"] });
    expect(done.map((j) => j.payload.tone)).toEqual(["casual", "casual"]);
    const target = (s.db.prepare("SELECT target_id FROM jobs WHERE id = ?").get(done[0].id) as { target_id: string }).target_id;
    expect(target).toBe(`${done[0].payload.ku.id}|${done[0].payload.level}`);
  });

  it("keeps the tone of a video already made for the student", async () => {
    const { s, ann, annId, courseId } = await annNeedingVideos();
    await work(s, { kinds: ["video"] });
    await ann.rpc("getPlaylist"); // the videos join their playlist: pinned, as casual
    await ann.rpc("updateSettings", { dialogue_tone: "academic" });
    const fx = s.courses.fixturesFor(annId)!;
    expect(fx.videos).toHaveLength(2);
    for (const v of fx.videos) expect(v.video_url).not.toMatch(/academic/);
    expect(stateOf(s, annId, courseId).made_tone ?? {}).toEqual({});
    expect(stateOf(s, annId, courseId).settings).toBeUndefined(); // settings are the profile's, not the course's
    expect(s.courses.videoRequests(courseId).map((r) => r.tone)).toEqual(["casual", "casual"]); // nothing remade
  });

  it("asks for the videos not made for the student yet in the new tone", async () => {
    const { s, ann, annId, courseId } = await annNeedingVideos(); // asked for as casual, not made yet
    await ann.rpc("updateSettings", { dialogue_tone: "academic" });
    // the casual requests stay (a classmate may want them; the worker may have started); academic ones join them
    expect(s.courses.videoRequests(courseId).map((r) => r.tone).sort()).toEqual(["academic", "academic", "casual", "casual"]);
    await work(s, { kinds: ["video"] });
    const videos = s.courses.fixturesFor(annId)!.videos;
    expect(videos).toHaveLength(2);
    for (const v of videos) expect(v.video_url).toMatch(/-academic\//);
    await ann.rpc("getPlaylist");
    expect(Object.values(stateOf(s, annId, courseId).made_tone)).toEqual(["academic", "academic"]);
  });

  it("logs the change for the researchers, and refuses an unknown tone", async () => {
    const s = makeServer();
    const ann = await student(s, "ann@nyu.edu");
    await ann.rpc("updateSettings", { dialogue_tone: "academic" });
    await expect(ann.rpc("updateSettings", { dialogue_tone: "pirate" })).rejects.toThrow(/unknown tone/);
    const annId = (s.db.prepare("SELECT id FROM users WHERE email = 'ann@nyu.edu'").get() as { id: string }).id;
    const profile = JSON.parse((s.db.prepare("SELECT json FROM user_profile WHERE user_id = ?").get(annId) as { json: string }).json);
    expect(profile.settings.dialogue_tone).toBe("academic");
    expect(profile.events.filter((e: any) => e.verb === "tone_chosen").map((e: any) => e.result)).toEqual([{ tone: "academic", from: "casual" }]);
  });
});

describe("switched off (SYLLABYTE_DIALOGUE_TONE=off, as Courses config)", () => {
  const off = { config: { dialogue_tone: false } };

  it("refuses a new choice and makes casual videos", async () => {
    const { s, ann, courseId } = await annNeedingVideos(off);
    const res = await ann.post("/api/rpc/updateSettings", { args: [{ dialogue_tone: "academic" }] });
    expect(res.status).toBe(400);
    expect(await res.json()).toMatchObject({ error: expect.stringMatching(/switched off/) });
    expect((await ann.rpc<any>("getMe")).course.config.dialogue_tone).toBe(false); // the app hides the setting
    for (const r of s.courses.videoRequests(courseId)) expect(r.tone).toBe("casual");
  });

  it("keeps a choice made before it was switched off", async () => {
    const on = await annNeedingVideos({}, undefined, "academic");
    const again = makeServer({ db: on.s.db, ...off });
    expect(again.courses.videoRequests(on.courseId).map((r) => r.tone)).toEqual(["academic", "academic"]);
    await work(again, { kinds: ["video"] });
    expect(again.courses.fixturesFor(on.annId)!.videos.every((v) => v.video_url.includes("-academic/"))).toBe(true);
  });

  it("leaves other settings alone", async () => {
    const s = makeServer(off);
    const ann = await student(s, "ann@nyu.edu");
    await ann.rpc("updateSettings", { captions: false });
    expect((await ann.rpc<any>("getMe")).settings.captions).toBe(false);
  });
});

describe("a database from before the dialogue tone", () => {
  it("keeps every video and request, as casual, under the new key", () => {
    const path = mkdtempSync(tmpdir() + "/syllabyte-db-") + "/old.db";
    const fresh = openDb(path);
    // the tables as they were with the emphasis and no tone
    fresh.exec(`PRAGMA foreign_keys = OFF; DROP TABLE video_requests; DROP TABLE videos;
      CREATE TABLE video_requests (
        course_id TEXT NOT NULL REFERENCES courses (id) ON DELETE CASCADE, ku_id TEXT NOT NULL,
        level INTEGER NOT NULL CHECK (level IN (1, 2, 3)), lecture_n INTEGER NOT NULL, prereq_ids TEXT NOT NULL,
        first_user_id TEXT NOT NULL REFERENCES users (id), requested_at INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'making', 'ready', 'failed')),
        emphasis TEXT NOT NULL DEFAULT 'balanced' CHECK (emphasis IN ('intuition', 'balanced', 'formal')),
        PRIMARY KEY (course_id, ku_id, level, emphasis));
      CREATE TABLE videos (
        course_id TEXT NOT NULL REFERENCES courses (id) ON DELETE CASCADE, ku_id TEXT NOT NULL,
        level INTEGER NOT NULL CHECK (level IN (1, 2, 3)), video_json TEXT NOT NULL, items_json TEXT NOT NULL,
        flags_json TEXT NOT NULL DEFAULT '[]', made_at INTEGER NOT NULL,
        emphasis TEXT NOT NULL DEFAULT 'balanced' CHECK (emphasis IN ('intuition', 'balanced', 'formal')),
        PRIMARY KEY (course_id, ku_id, level, emphasis));
      INSERT INTO video_requests VALUES ('c1', 'ku-a', 2, 1, '[]', 'u1', 5, 'ready', 'formal');
      INSERT INTO videos VALUES ('c1', 'ku-a', 2, '{}', '[]', '[]', 6, 'formal');`);
    fresh.close();
    const db = openDb(path);
    db.exec("PRAGMA foreign_keys = OFF");
    expect(db.prepare("SELECT ku_id, emphasis, tone, status FROM video_requests").all()).toEqual([{ ku_id: "ku-a", emphasis: "formal", tone: "casual", status: "ready" }]);
    expect(db.prepare("SELECT ku_id, emphasis, tone, made_at FROM videos").all()).toEqual([{ ku_id: "ku-a", emphasis: "formal", tone: "casual", made_at: 6 }]);
    db.prepare("INSERT INTO videos (course_id, ku_id, level, emphasis, tone, video_json, items_json, made_at) VALUES ('c1', 'ku-a', 2, 'formal', 'academic', '{}', '[]', 7)").run();
    expect(db.prepare("SELECT COUNT(*) AS n FROM videos").get()).toEqual({ n: 2 });
    db.close();
  });
});
