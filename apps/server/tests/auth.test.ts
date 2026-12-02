import { describe, expect, it } from "vitest";
import { makeServer } from "./helpers";

const codeOf = (text: string) => /code is (\S+?)\./.exec(text)![1];

describe("sign-in", () => {
  it("emails a code only to allowlisted addresses, and answers the same either way", async () => {
    const s = makeServer();
    s.auth.addToAllowlist("in@nyu.edu", "student");
    const a = await s.post("/api/auth/request-code", { email: "in@nyu.edu" });
    const b = await s.post("/api/auth/request-code", { email: "out@nyu.edu" });
    expect(a.status).toBe(200);
    expect(await a.json()).toEqual(await b.json());
    expect(s.mailer.sent.map((m) => m.to)).toEqual(["in@nyu.edu"]);
    expect(s.mailer.sent[0].text).toMatch(/code is [2-9A-Z]{6}\./);
  });

  it("is case and space insensitive on the email and the code", async () => {
    const s = makeServer();
    s.auth.addToAllowlist("Ann@NYU.edu", "student");
    await s.post("/api/auth/request-code", { email: "  ann@nyu.EDU " });
    const code = codeOf(s.mailer.sent[0].text).toLowerCase();
    const res = await s.post("/api/auth/verify", { email: "ANN@nyu.edu", code: ` ${code} ` });
    expect(res.status).toBe(200);
  });

  it("gives a session and a pseudonymous participant code, the same on the next sign-in", async () => {
    const s = makeServer();
    const first = await s.signIn("ann@nyu.edu");
    const me1 = (await (await first.get("/api/session")).json()) as { participant_code: string; role: string; email: string };
    expect(me1.participant_code).toMatch(/^S-[2-9A-Z]{5}$/);
    expect(me1.participant_code).not.toContain("ann");
    const again = await s.signIn("ann@nyu.edu");
    const me2 = (await (await again.get("/api/session")).json()) as { participant_code: string };
    expect(me2.participant_code).toBe(me1.participant_code);
  });

  it("works once", async () => {
    const s = makeServer();
    s.auth.addToAllowlist("ann@nyu.edu", "student");
    await s.post("/api/auth/request-code", { email: "ann@nyu.edu" });
    const code = codeOf(s.mailer.sent[0].text);
    expect((await s.post("/api/auth/verify", { email: "ann@nyu.edu", code })).status).toBe(200);
    expect((await s.post("/api/auth/verify", { email: "ann@nyu.edu", code })).status).toBe(401);
  });

  it("expires after 10 minutes", async () => {
    let now = 1_000_000;
    const s = makeServer({ clock: () => now });
    s.auth.addToAllowlist("ann@nyu.edu", "student");
    await s.post("/api/auth/request-code", { email: "ann@nyu.edu" });
    now += 10 * 60_000 + 1;
    expect((await s.post("/api/auth/verify", { email: "ann@nyu.edu", code: codeOf(s.mailer.sent[0].text) })).status).toBe(401);
  });

  it("locks a code after 5 wrong guesses, even if the next guess is right", async () => {
    const s = makeServer();
    s.auth.addToAllowlist("ann@nyu.edu", "student");
    await s.post("/api/auth/request-code", { email: "ann@nyu.edu" });
    const code = codeOf(s.mailer.sent[0].text);
    const wrong = code === "AAAAAA" ? "BBBBBB" : "AAAAAA";
    for (let i = 0; i < 5; i++) expect((await s.post("/api/auth/verify", { email: "ann@nyu.edu", code: wrong })).status).toBe(401);
    expect((await s.post("/api/auth/verify", { email: "ann@nyu.edu", code })).status).toBe(401);
  });

  it("sends at most 5 codes an hour to one address", async () => {
    const s = makeServer();
    s.auth.addToAllowlist("ann@nyu.edu", "student");
    for (let i = 0; i < 8; i++) await s.post("/api/auth/request-code", { email: "ann@nyu.edu" });
    expect(s.mailer.sent).toHaveLength(5);
  });

  it("ends a session when the email leaves the allowlist, and on logout", async () => {
    const s = makeServer();
    const ann = await s.signIn("ann@nyu.edu");
    expect((await ann.get("/api/session")).status).toBe(200);
    s.db.prepare("DELETE FROM allowlist WHERE email = ?").run("ann@nyu.edu");
    expect((await ann.get("/api/session")).status).toBe(401);

    const bob = await s.signIn("bob@nyu.edu");
    expect((await bob.post("/api/session/logout", {})).status).toBe(200);
    expect((await bob.get("/api/session")).status).toBe(401);
  });

  it("rejects calls without a valid token", async () => {
    const s = makeServer();
    expect((await s.post("/api/rpc/getMe", { args: [] })).status).toBe(401);
    expect((await s.post("/api/rpc/getMe", { args: [] }, { Authorization: "Bearer nope" })).status).toBe(401);
  });
});

describe("cors", () => {
  it("is off unless an origin is configured", async () => {
    const s = makeServer();
    const res = await s.app.request("/api/health", { headers: { Origin: "http://localhost:8081" } });
    expect(res.headers.get("access-control-allow-origin")).toBeNull();
  });
});

describe("App Review's password sign-in", () => {
  const PASSWORD = "correct-horse-battery-staple";

  it("is off unless the server names the account", async () => {
    const s = makeServer();
    s.auth.addToAllowlist("review@syllabyte.app", "student");
    expect((await s.post("/api/auth/password", { email: "review@syllabyte.app", password: PASSWORD })).status).toBe(401);
  });

  it("refuses a short password or an address that isn't an email", () => {
    const s = makeServer();
    expect(() => s.auth.enableReviewLogin("review@syllabyte.app", "short")).toThrow(/at least 16/);
    expect(() => s.auth.enableReviewLogin("review", PASSWORD)).toThrow(/email/);
  });

  it("gives a working student session that is never a study participant's", async () => {
    const s = makeServer();
    s.auth.enableReviewLogin("Review@SyllaByte.app", PASSWORD);
    const res = await s.post("/api/auth/password", { email: " review@syllabyte.APP ", password: PASSWORD });
    expect(res.status).toBe(200);
    const body = (await res.json()) as { token: string; email: string; role: string; study_participant: boolean };
    expect(body).toMatchObject({ email: "review@syllabyte.app", role: "student", study_participant: false });
    const me = await s.app.request("/api/session", { headers: { Authorization: `Bearer ${body.token}` } });
    expect(await me.json()).toMatchObject({ email: "review@syllabyte.app", study_participant: false });
  });

  it("turns down a wrong password, and any other account even with the right one", async () => {
    const s = makeServer();
    s.auth.enableReviewLogin("review@syllabyte.app", PASSWORD);
    s.auth.addToAllowlist("ann@nyu.edu", "student");
    expect((await s.post("/api/auth/password", { email: "review@syllabyte.app", password: PASSWORD + "x" })).status).toBe(401);
    expect((await s.post("/api/auth/password", { email: "ann@nyu.edu", password: PASSWORD })).status).toBe(401);
    expect((await s.post("/api/auth/password", { email: "review@syllabyte.app" })).status).toBe(401);
  });

  it("stops after 10 wrong passwords in an hour, then works again", async () => {
    let now = 1_000_000;
    const s = makeServer({ clock: () => now });
    s.auth.enableReviewLogin("review@syllabyte.app", PASSWORD);
    for (let i = 0; i < 10; i++) await s.post("/api/auth/password", { email: "review@syllabyte.app", password: `wrong-${i}` });
    expect((await s.post("/api/auth/password", { email: "review@syllabyte.app", password: PASSWORD })).status).toBe(401);
    now += 3600_000 + 1;
    expect((await s.post("/api/auth/password", { email: "review@syllabyte.app", password: PASSWORD })).status).toBe(200);
  });

  it("keeps the same identity on the next sign-in, and doesn't count other emails' guesses", async () => {
    const s = makeServer();
    s.auth.enableReviewLogin("review@syllabyte.app", PASSWORD);
    for (let i = 0; i < 12; i++) await s.post("/api/auth/password", { email: "someone@nyu.edu", password: `guess-${i}` });
    const a = (await (await s.post("/api/auth/password", { email: "review@syllabyte.app", password: PASSWORD })).json()) as { participant_code: string };
    const b = (await (await s.post("/api/auth/password", { email: "review@syllabyte.app", password: PASSWORD })).json()) as { participant_code: string };
    expect(b.participant_code).toBe(a.participant_code);
  });
});
