import { existsSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { DELETED_USER } from "../src/accounts";
import { work } from "./fakeWorker";
import { annNeedingVideos, DECKS, multipart, student, type Server } from "./scenarios";

const row = (s: Server, q: string, ...a: string[]) => s.db.prepare(q).get(...a) as any;

describe("deleting an account", () => {
  it("removes the student's sign-in and own data, and keeps what the course shares", async () => {
    const { s, ann, annId, courseId } = await annNeedingVideos();
    const deck = row(s, "SELECT id, file_path FROM decks WHERE course_id = ? LIMIT 1", courseId);
    const syllabusPath = row(s, "SELECT syllabus_path FROM courses WHERE id = ?", courseId).syllabus_path;
    expect(row(s, "SELECT COUNT(*) AS n FROM video_requests WHERE first_user_id = ?", annId).n).toBeGreaterThan(0);

    expect((await ann.post("/api/account/delete", {})).status).toBe(200);

    // signed out everywhere, and nothing left that names her
    expect((await ann.get("/api/session")).status).toBe(401);
    expect(row(s, "SELECT 1 AS x FROM users WHERE id = ? OR email = 'ann@nyu.edu'", annId)).toBeUndefined();
    expect(row(s, "SELECT 1 AS x FROM allowlist WHERE email = 'ann@nyu.edu'")).toBeUndefined();
    for (const table of ["sessions", "user_state", "user_profile", "course_state", "course_members", "syllabus_uploads", "deck_uploads", "active_course", "study_clock"]) {
      expect(row(s, `SELECT COUNT(*) AS n FROM ${table} WHERE user_id = ?`, annId).n, table).toBe(0);
    }
    for (const table of ["login_codes", "login_links"]) expect(row(s, `SELECT COUNT(*) AS n FROM ${table} WHERE email = 'ann@nyu.edu'`).n, table).toBe(0);

    // the course, its decks and the videos asked for stay for classmates, credited to no one
    expect(row(s, "SELECT created_by FROM courses WHERE id = ?", courseId).created_by).toBe(DELETED_USER);
    expect(row(s, "SELECT first_user_id FROM decks WHERE id = ?", deck.id).first_user_id).toBe(DELETED_USER);
    expect(row(s, "SELECT COUNT(*) AS n FROM video_requests WHERE first_user_id = ?", DELETED_USER).n).toBeGreaterThan(0);
    expect(existsSync(deck.file_path) && existsSync(syllabusPath)).toBe(true);
  });

  it("deletes a classmate's own copies of shared files, and leaves the course working for the others", async () => {
    const { s, ann, courseId } = await annNeedingVideos();
    const bob = await student(s, "bob@nyu.edu");
    expect(await multipart(bob, "/api/courses", "syllabus", [{ name: "syllabus.pdf", text: "Syllabus of CS-UH 2219E" }])).toBe(200);
    await work(s);
    expect((await bob.json("/api/courses/mine")).course.id).toBe(courseId);
    expect(await multipart(bob, `/api/courses/${courseId}/slides`, "files", [DECKS[0]])).toBe(200);
    await work(s, { kinds: ["deck_read", "placement"] });
    const bobId = row(s, "SELECT id FROM users WHERE email = 'bob@nyu.edu'").id;
    const bobFiles = [
      row(s, "SELECT file_path FROM syllabus_uploads WHERE user_id = ?", bobId).file_path,
      row(s, "SELECT file_path FROM deck_uploads WHERE user_id = ?", bobId).file_path,
    ];
    expect(bobFiles.every(existsSync)).toBe(true);

    expect((await bob.post("/api/account/delete", {})).status).toBe(200);

    expect(bobFiles.some(existsSync)).toBe(false);
    expect(row(s, "SELECT COUNT(*) AS n FROM course_members WHERE course_id = ?", courseId).n).toBe(1);
    expect((await ann.json("/api/courses/mine")).course.id).toBe(courseId);
  });

  it("needs a session, and the deleted placeholder can never sign in", async () => {
    const { s, ann } = await annNeedingVideos();
    expect((await s.post("/api/account/delete", {})).status).toBe(401);
    await ann.post("/api/account/delete", {});
    await s.post("/api/auth/request-code", { email: "deleted account" });
    expect(s.mailer.sent.filter((m) => m.to === "deleted account")).toHaveLength(0);
  });
});
