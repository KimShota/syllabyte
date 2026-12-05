import { describe, expect, it, vi } from "vitest";
import { ApiError, createBackend, createEventQueue } from "@syllabyte/core/api/remote";
import type { ClientEvent } from "@syllabyte/core/events";
import { work } from "./fakeWorker";
import { makeServer } from "./helpers";

/** The phone's backend client wired straight to the server app, no network. */
function phone(s: ReturnType<typeof makeServer>) {
  const log = { changed: 0, unauthorized: 0, connection: [] as boolean[] };
  let token: string | null = null;
  const fetchApp = ((url: string, init?: RequestInit) => s.app.request(new URL(url).pathname, init)) as typeof fetch;
  const backend = createBackend({
    base: "http://server",
    token: () => token,
    visit: () => "launch-1",
    onUnauthorized: () => {
      log.unauthorized += 1;
      token = null;
    },
    onChanged: () => {
      log.changed += 1;
    },
    onConnection: (ok) => log.connection.push(ok),
    fetch: fetchApp,
  });
  return {
    backend,
    log,
    setToken: (t: string | null) => (token = t),
    /** sign in the way the app does: ask for a code, read the email, verify */
    async signIn(email: string) {
      s.auth.addToAllowlist(email, "student");
      await backend.requestCode(email);
      const code = /code is (\S+?)\./.exec(s.mailer.sent.findLast((m) => m.to === email)!.text)![1];
      const res = await backend.verifyCode(email, code);
      token = res.token;
      return res;
    },
  };
}

describe("the phone's backend client", () => {
  it("creates a verified account that is a study participant and can upload a syllabus; consent stays unset until the app records it", async () => {
    const s = makeServer();
    const p = phone(s);
    await p.backend.requestEmailLink("new@example.com", "syllabyte://signin", "signup");
    const link = new URL(s.mailer.sent[0].text.match(/https?:\/\/[^\s]+/)![0]);
    const result = await p.backend.verifyEmailLink(link.searchParams.get("ticket")!);
    expect(result).toMatchObject({ email: "new@example.com", role: "student", study_participant: true });
    p.setToken(result.token);
    expect((await p.backend.api.getMe()).consent).toBeNull();
    expect((await p.backend.session()).study_participant).toBe(true);
    await p.backend.courses.create({ name: "syllabus.pdf", uri: "file:///syllabus.pdf", file: new Blob(["Syllabus of CS-UH 2219E"]) });
    await work(s);
    expect((await p.backend.courses.mine()).status).toBe("ready");
  });

  it("exchanges an email link for a working app session without code entry", async () => {
    const s = makeServer();
    const p = phone(s);
    s.auth.addToAllowlist("ann@nyu.edu", "student");
    await p.backend.requestEmailLink("ann@nyu.edu", "syllabyte://signin");
    const link = new URL(s.mailer.sent[0].text.match(/https?:\/\/[^\s]+/)![0]);
    const result = await p.backend.verifyEmailLink(link.searchParams.get("ticket")!);
    p.setToken(result.token);
    expect(result.email).toBe("ann@nyu.edu");
    expect((await p.backend.api.getMe()).participant_code).toBe(result.participant_code);
  });

  it("signs App Review in with a password, without giving research consent", async () => {
    const s = makeServer();
    const p = phone(s);
    s.auth.enableReviewLogin("review@syllabyte.app", "correct-horse-battery-staple");
    await expect(p.backend.signInWithPassword("review@syllabyte.app", "wrong-password-here")).rejects.toMatchObject({ status: 401 });
    const result = await p.backend.signInWithPassword("review@syllabyte.app", "correct-horse-battery-staple");
    expect(result).toMatchObject({ email: "review@syllabyte.app", role: "student", study_participant: false });
    p.setToken(result.token);
    expect((await p.backend.api.getMe()).consent).toBeNull();
  });

  it("deletes the account, after which the session is gone", async () => {
    const s = makeServer();
    const p = phone(s);
    await p.signIn("ann@nyu.edu");
    await p.backend.deleteAccount();
    await expect(p.backend.session()).rejects.toMatchObject({ status: 401 });
    expect(s.db.prepare("SELECT 1 FROM users WHERE email = 'ann@nyu.edu'").get()).toBeUndefined();
  });

  it("signs in with an emailed code and then calls the Api like the mock", async () => {
    const s = makeServer();
    const p = phone(s);
    const res = await p.signIn("ann@nyu.edu");
    expect(res.participant_code).toMatch(/^S-/);
    const me = await p.backend.api.getMe();
    expect(me.participant_code).toBe(res.participant_code);
    expect(me.consent).toBeNull();
  });

  it("tells the screens to refetch after a write, not after a read", async () => {
    const s = makeServer();
    const p = phone(s);
    await p.signIn("ann@nyu.edu");
    await p.backend.api.getMe();
    await p.backend.api.getPlaylist().catch(() => undefined);
    expect(p.log.changed).toBe(0);
    await p.backend.api.postConsent(true);
    expect(p.log.changed).toBe(1);
    expect((await p.backend.api.getMe()).consent).toBe("research");
  });

  it("rejects a wrong code with a 401 ApiError", async () => {
    const s = makeServer();
    const p = phone(s);
    s.auth.addToAllowlist("ann@nyu.edu", "student");
    await p.backend.requestCode("ann@nyu.edu");
    await expect(p.backend.verifyCode("ann@nyu.edu", "ZZZZZZ")).rejects.toMatchObject({ status: 401 });
  });

  it("does not call the server without a session", async () => {
    const s = makeServer();
    const p = phone(s);
    await expect(p.backend.api.getMe()).rejects.toMatchObject({ status: 401 });
    expect(p.log.connection).toEqual([]);
  });

  it("signs the student out when the server turns the session down", async () => {
    const s = makeServer();
    const p = phone(s);
    p.setToken("a-token-the-server-never-issued");
    await expect(p.backend.api.getMe()).rejects.toBeInstanceOf(ApiError);
    expect(p.log.unauthorized).toBe(1);
  });

  it("passes the rules' error messages through", async () => {
    const s = makeServer();
    const p = phone(s);
    await p.signIn("ann@nyu.edu");
    await expect(p.backend.api.getSitting("not-a-sitting")).rejects.toMatchObject({ status: 400 });
  });

  it("reports an unreachable server instead of throwing something obscure", async () => {
    const log: boolean[] = [];
    const backend = createBackend({
      base: "http://nowhere",
      token: () => "t",
      visit: () => "v",
      onUnauthorized: () => {},
      onChanged: () => {},
      onConnection: (ok) => log.push(ok),
      fetch: (() => Promise.reject(new TypeError("Network request failed"))) as typeof fetch,
    });
    await expect(backend.api.getMe()).rejects.toMatchObject({ status: 0, message: "Can't reach the server" });
    expect(log).toEqual([false]);
  });

  it("is not mistaken for a promise when awaited", async () => {
    const s = makeServer();
    const p = phone(s);
    expect(await Promise.resolve(p.backend.api)).toBe(p.backend.api);
  });

  it("sends events that the server logs with its own context", async () => {
    const s = makeServer();
    const p = phone(s);
    await p.signIn("ann@nyu.edu");
    await p.backend.api.postConsent(true);
    await p.backend.sendEvents([{ verb: "video_play", object: { type: "video", id: "v" }, screen: "/player/v", device: "mobile", orientation: "portrait" }]);
    const data = (await p.backend.api.exportMyData()) as { events: { verb: string }[] };
    expect(data.events.map((e) => e.verb)).toContain("video_play");
  });

  it("logs out", async () => {
    const s = makeServer();
    const p = phone(s);
    const { token } = await p.signIn("ann@nyu.edu");
    await p.backend.logout();
    p.setToken(token);
    await expect(p.backend.session()).rejects.toMatchObject({ status: 401 });
  });
});

const ev = (n: number): ClientEvent => ({ verb: "video_play", object: { type: "video", id: String(n) }, screen: "/", device: "mobile", orientation: "portrait" });

describe("the event queue", () => {
  it("sends a batch once enough are waiting", async () => {
    const send = vi.fn(async (_batch: ClientEvent[]) => {});
    const q = createEventQueue(send, { max: 3, delayMs: 10_000 });
    q.push(ev(1));
    q.push(ev(2));
    expect(send).not.toHaveBeenCalled();
    q.push(ev(3));
    await q.flush();
    expect(send).toHaveBeenCalledTimes(1);
    expect(send.mock.calls[0][0]).toHaveLength(3);
  });

  it("sends what is waiting after the delay", async () => {
    vi.useFakeTimers();
    const send = vi.fn(async () => {});
    const q = createEventQueue(send, { delayMs: 4000 });
    q.push(ev(1));
    await vi.advanceTimersByTimeAsync(4001);
    expect(send).toHaveBeenCalledTimes(1);
    vi.useRealTimers();
  });

  it("keeps a failed batch and sends it with the next one", async () => {
    let fail = true;
    const sent: ClientEvent[][] = [];
    const q = createEventQueue(
      async (batch) => {
        if (fail) throw new Error("offline");
        sent.push(batch);
      },
      { delayMs: 10_000 },
    );
    q.push(ev(1));
    await q.flush();
    expect(q.size()).toBe(1);
    fail = false;
    q.push(ev(2));
    await q.flush();
    expect(sent.flat().map((e) => e.object.id)).toEqual(["1", "2"]);
    expect(q.size()).toBe(0);
  });

  const withId = (n: number): ClientEvent => ({ ...ev(n), event_id: `ev-${n}`, occurred_at: 1000 + n });

  it("keeps an event until the server acknowledges its id", async () => {
    const sent: string[][] = [];
    let ack = (batch: ClientEvent[]) => batch.map((e) => e.event_id!).filter((id) => id !== "ev-2"); // ev-2 not acknowledged
    const q = createEventQueue(async (batch) => {
      sent.push(batch.map((e) => e.event_id!));
      return ack(batch);
    }, { delayMs: 10_000, retryMs: [10_000] });
    [1, 2, 3].forEach((n) => q.push(withId(n)));
    await q.flush();
    expect(q.size()).toBe(1);
    ack = (batch) => batch.map((e) => e.event_id!);
    await q.flush();
    expect(sent).toEqual([["ev-1", "ev-2", "ev-3"], ["ev-2"]]);
    expect(q.size()).toBe(0);
  });

  it("survives the app closing: a new queue restores what the old one stored and sends it", async () => {
    let raw: string | null = null;
    const storage = { load: async () => raw, save: async (r: string) => { raw = r; } };
    const offline = createEventQueue(async () => { throw new Error("offline"); }, { storage, delayMs: 10_000, retryMs: [60_000] });
    offline.push(withId(1));
    offline.push(withId(2));
    await offline.flush();
    offline.clear = () => {}; // the app was closed, not signed out
    const sent: ClientEvent[] = [];
    const next = createEventQueue(async (batch) => { sent.push(...batch); return batch.map((e) => e.event_id!); }, { storage });
    await next.restore();
    expect(sent.map((e) => e.event_id)).toEqual(["ev-1", "ev-2"]);
    expect(JSON.parse(raw!)).toEqual([]);
  });

  it("retries a failed batch by itself after a delay, without waiting for the next event", async () => {
    vi.useFakeTimers();
    let up = false;
    const sent: ClientEvent[] = [];
    const q = createEventQueue(async (batch) => {
      if (!up) throw new Error("offline");
      sent.push(...batch);
      return batch.map((e) => e.event_id!);
    }, { delayMs: 1000, retryMs: [5000] });
    q.push(withId(1));
    await vi.advanceTimersByTimeAsync(1001);
    expect(sent).toEqual([]);
    up = true;
    await vi.advanceTimersByTimeAsync(5001);
    expect(sent.map((e) => e.event_id)).toEqual(["ev-1"]);
    vi.useRealTimers();
  });

  it("an older server that names no ids took the whole batch: nothing is resent", async () => {
    const sent: ClientEvent[][] = [];
    const q = createEventQueue(async (batch) => { sent.push(batch); return undefined; }, { delayMs: 10_000 });
    q.push(withId(1));
    q.push(withId(2));
    await q.flush();
    await q.flush();
    expect(sent).toHaveLength(1);
    expect(q.size()).toBe(0);
  });

  it("a batch the server answers but acknowledges none of backs off like a failure, growing the delay", async () => {
    vi.useFakeTimers();
    let calls = 0;
    const q = createEventQueue(async () => { calls += 1; return []; }, { delayMs: 1000, retryMs: [5000, 20_000, 60_000] });
    q.push(withId(1));
    await vi.advanceTimersByTimeAsync(1001); // first try
    await vi.advanceTimersByTimeAsync(5001); // retry after 5 s
    await vi.advanceTimersByTimeAsync(5001); // not yet: the next wait is 20 s
    expect(calls).toBe(2);
    await vi.advanceTimersByTimeAsync(15_001);
    expect(calls).toBe(3);
    q.clear();
    vi.useRealTimers();
  });

  it("an older server's answer to sendEvents names no ids", async () => {
    const fetchOld = (async () => new Response(JSON.stringify({ accepted: 1 }), { status: 200 })) as unknown as typeof fetch;
    const backend = createBackend({ base: "http://old", token: () => "t", visit: () => "v", onUnauthorized: () => {}, onChanged: () => {}, onConnection: () => {}, fetch: fetchOld });
    expect(await backend.sendEvents([withId(1)])).toBeUndefined();
  });

  it("the phone's events reach the server once even when a batch is resent", async () => {
    const s = makeServer();
    const p = phone(s);
    await p.signIn("ann@nyu.edu");
    await p.backend.api.postConsent(true);
    const batch = [withId(7)].map((e) => ({ ...e, occurred_at: Date.now() }));
    expect(await p.backend.sendEvents(batch)).toEqual(["ev-7"]);
    expect(await p.backend.sendEvents(batch)).toEqual(["ev-7"]);
    const data = (await p.backend.api.exportMyData()) as { events: { id: string }[] };
    expect(data.events.filter((e) => e.id === "ev-7")).toHaveLength(1);
  });

  it("drops the oldest beyond its cap, and forgets everything on clear", async () => {
    const q = createEventQueue(async () => { throw new Error("offline"); }, { max: 1000, keep: 3, delayMs: 10_000 });
    for (let i = 1; i <= 5; i++) {
      q.push(ev(i));
      await q.flush();
    }
    expect(q.size()).toBe(3);
    q.clear();
    expect(q.size()).toBe(0);
  });
});

describe("the phone's course calls", () => {
  it.each([false, true])("saves syllabus and slides together and finishes after a server restart (existing course: %s)", async (existing) => {
    const s = makeServer();
    if (existing) {
      const classmate = phone(s);
      await classmate.signIn("classmate@nyu.edu");
      await classmate.backend.courses.create(file("syllabus.pdf", "Syllabus of CS-UH 2219E"));
      await work(s);
    }
    const p = phone(s);
    await p.signIn("ann@nyu.edu");
    await p.backend.courses.create(file("syllabus.pdf", "Syllabus of CS-UH 2219E"), [
      file("later.pdf", "Selection bias explained\norder 2\nmore"),
      file("intro.pdf", "Potential outcomes intro\norder 1\nmore"),
    ]);
    expect(s.db.prepare("SELECT COUNT(*) AS n FROM syllabus_slides").get()).toMatchObject({ n: 2 });

    // No more phone calls: a new server instance and its worker complete the saved upload.
    const restarted = makeServer({ db: s.db });
    const jobs = await work(restarted);
    expect(jobs.filter((j) => j.kind === "deck")).toHaveLength(2);
    expect(s.db.prepare("SELECT COUNT(*) AS n FROM syllabus_slides").get()).toMatchObject({ n: 0 });
    const after = await p.backend.courses.mine();
    expect(after.status === "ready" && after.course.lectures.map((l) => [l.title, l.state])).toEqual([
      ["Potential outcomes intro", "ready"], ["Selection bias explained", "ready"],
    ]);
    if (after.status !== "ready") throw new Error("course not ready");
    expect(await p.backend.courses.uploads(after.course.id)).toEqual([]);
  });

  it("rejects invalid bundled slides before queuing the syllabus", async () => {
    const s = makeServer();
    const p = phone(s);
    await p.signIn("ann@nyu.edu");
    await expect(p.backend.courses.create(file("syllabus.pdf", "Syllabus"), [file("deck.key", "Keynote")])).rejects.toThrow(/Export To > PDF/);
    expect(s.db.prepare("SELECT COUNT(*) AS n FROM syllabus_uploads").get()).toMatchObject({ n: 0 });
    expect(s.db.prepare("SELECT COUNT(*) AS n FROM jobs").get()).toMatchObject({ n: 0 });
  });

  const file = (name: string, text: string) => ({ name, uri: `file:///${name}`, file: new Blob([text]) });

  it("adds a course from the syllabus and processes slides automatically", async () => {
    const s = makeServer();
    const p = phone(s);
    await p.signIn("ann@nyu.edu");
    expect(await p.backend.courses.mine()).toEqual({ status: "none" });

    await p.backend.courses.create(file("syllabus.pdf", "Syllabus of CS-UH 2219E"));
    expect(await p.backend.courses.mine()).toEqual({ status: "reading" });
    await work(s);
    const mine = await p.backend.courses.mine();
    if (mine.status !== "ready") throw new Error("no course");
    expect(mine.course.lectures).toEqual([]);

    const changedBefore = p.log.changed;
    const added = await p.backend.courses.addSlides(mine.course.id, [file("lecture1.pdf", "Potential outcomes intro\nmore")]);
    expect(added.map((u) => u.status)).toEqual(["reading"]);
    expect(p.log.changed).toBeGreaterThan(changedBefore);
    await work(s);
    expect(await p.backend.courses.uploads(mine.course.id)).toEqual([]);
    const after = await p.backend.courses.mine();
    expect(after.status === "ready" && after.course.lectures.map((l) => [l.title, l.state])).toEqual([["Potential outcomes intro", "ready"]]);

    // a check waiting for a question the worker gave up on can ask for it again
    await p.backend.courses.retryQuestion({ ku_id: "ku-potential-outcomes-intro-a", tier: "applied" });
  });

  it("passes the server's message on", async () => {
    const s = makeServer();
    const p = phone(s);
    await p.signIn("ann@nyu.edu");
    await expect(p.backend.courses.create(file("notes.txt", "x"))).rejects.toThrow(/PDF or Word/);
  });
});

