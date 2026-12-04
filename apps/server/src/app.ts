import { Hono, type Context } from "hono";
import { bodyLimit } from "hono/body-limit";
import { cors } from "hono/cors";
import type { UploadOrderEntry } from "@syllabyte/core/api/types";
import { studyCsv } from "@syllabyte/core/logic/instruments";
import { EmphasisError, emphasisCsv, overrideEmphasis } from "./emphasis";
import type { DemoState, Emphasis, ItemTier } from "@syllabyte/core/types";
import { deleteAccount } from "./accounts";
import { Auth, type User } from "./auth";
import { advanceClock, advanceToModuleEnd, getClock, resetClock } from "./clock";
import { closeSync, existsSync, openSync, readFileSync, readSync, statSync } from "node:fs";
import { extname } from "node:path";
import type { Courses } from "./courses";
import type { Db } from "./db";
import { FIX } from "@syllabyte/core/fixtures";
import { allReports, reportsCsv } from "./reports";
import { NO_COURSE } from "./state";
import { RPC_METHODS, StateRunner, callMethod, trackClientEvents, type ClientEvent } from "./runner";
import { UploadError, parseVariant, type Uploads } from "./uploads";

/** How long a link to an uploaded file works: long enough to open it, short enough that a shared link soon dies. */
const FILE_LINK_MS = 5 * 60 * 1000;
const FILE_TYPES: Record<string, string> = {
  ".pdf": "application/pdf",
  ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
};

/** How long a video's links work: a long session, so the player can seek and resume; a shared link soon dies. */
const MEDIA_LINK_MS = 12 * 60 * 60 * 1000;
const MEDIA_TYPES: Record<string, string> = { ".mp4": "video/mp4", ".jpg": "image/jpeg", ".vtt": "text/vtt" };
/** a video's files, sent by the worker (src/uploads.ts VIDEO_FILES) */
const MAX_VIDEO_FILE_BYTES = 200 * 1024 * 1024;
const isWorkerFile = (path: string) => /^\/api\/worker\/jobs\/[^/]+\/files\/[^/]+$/.test(path);

/** A file with HTTP range support (the phone's player asks for ranges, and iOS needs the 206). */
function serveFile(c: Context, path: string, type: string): Response {
  const size = statSync(path).size;
  const base = { "Content-Type": type, "Accept-Ranges": "bytes", "Cache-Control": "private, max-age=3600" };
  const range = /^bytes=(\d*)-(\d*)$/.exec(c.req.header("Range") ?? "");
  if (!range || (range[1] === "" && range[2] === "")) return c.body(readFileSync(path), 200, { ...base, "Content-Length": String(size) });
  let start = range[1] === "" ? Math.max(0, size - Number(range[2])) : Number(range[1]);
  let end = range[1] === "" || range[2] === "" ? size - 1 : Math.min(Number(range[2]), size - 1);
  if (start >= size || start > end) return c.body(null, 416, { ...base, "Content-Range": `bytes */${size}` });
  start = Math.max(0, start);
  end = Math.min(end, size - 1);
  const buf = Buffer.alloc(end - start + 1);
  const fd = openSync(path, "r");
  try {
    readSync(fd, buf, 0, buf.length, start);
  } finally {
    closeSync(fd);
  }
  return c.body(buf, 206, { ...base, "Content-Length": String(buf.length), "Content-Range": `bytes ${start}-${end}/${size}` });
}

export interface Deps {
  db: Db;
  auth: Auth;
  runner: StateRunner;
  /** Uploaded courses (plan/slide-uploads-plan.md); the runner was given the same store. */
  courses: Courses;
  uploads: Uploads;
  /** The upload worker's shared secret (SYLLABYTE_WORKER_TOKEN); without one the worker routes are off. */
  workerToken?: string;
  /** Browsers only (the phone app doesn't need it): the origin allowed to call, e.g. the web build in development. */
  corsOrigin?: string;
  /** Email links use an HTTPS API origin in production and only return to registered app URLs. */
  emailLinks?: { publicBase?: string; redirectUrls?: string[]; allowExpoGo?: boolean };
}

type Env = { Variables: { user: User; token: string } };

const MAX_EVENTS = 200;
/** one event, as JSON: a larger one is refused (an event is a verb, an object and a small result) */
const MAX_EVENT_BYTES = 4096;
const isObject = (x: unknown): x is Record<string, unknown> => typeof x === "object" && x !== null && !Array.isArray(x);

async function json(c: Context): Promise<Record<string, unknown>> {
  try {
    const body = await c.req.json();
    return isObject(body) ? body : {};
  } catch {
    return {};
  }
}

/** Everything the phone calls, under /api. Built without a socket so tests can use `app.request`. */
export function createApp({ db, auth, runner, courses, uploads, workerToken, corsOrigin, emailLinks }: Deps): Hono<Env> {
  const app = new Hono<Env>();
  if (corsOrigin) app.use("/api/*", cors({ origin: corsOrigin, allowHeaders: ["Authorization", "Content-Type", "X-Visit"], allowMethods: ["GET", "POST", "OPTIONS"] }));
  // slide and syllabus files are checked one by one (100 MB each by default, src/uploads.ts); everything else is small
  const isUpload = (path: string) => /^\/api\/courses(\/[^/]+\/slides)?$/.test(path);
  const small = bodyLimit({ maxSize: 512 * 1024, onError: (c) => c.json({ error: "too large" }, 413) });
  const files = bodyLimit({ maxSize: 160 * 1024 * 1024, onError: (c) => c.json({ error: "Those files are too large together. Upload fewer at a time." }, 413) });
  const videoFile = bodyLimit({ maxSize: MAX_VIDEO_FILE_BYTES, onError: (c) => c.json({ error: "too large" }, 413) });
  const previewBody = bodyLimit({ maxSize: 8 * 1024 * 1024, onError: (c) => c.json({ error: "too large" }, 413) });
  const isPreviewBody = (path: string) => /^\/api\/worker\/jobs\/[^/]+\/(preview|pages\/\d+)$/.test(path);
  app.use("*", (c, next) => (isUpload(c.req.path) ? files(c, next) : isWorkerFile(c.req.path) ? videoFile(c, next) : isPreviewBody(c.req.path) ? previewBody(c, next) : small(c, next)));
  // the videos handed to a student carry links signed here (src/courses.ts fixturesFor)
  courses.mediaSigner = (subject) => auth.signLink(subject, MEDIA_LINK_MS);

  app.get("/api/health", (c) => c.json({ ok: true }));

  // ---- sign-in
  app.post("/api/auth/request-link", async (c) => {
    const { email, redirectUrl, intent = "signin" } = await json(c);
    if (intent !== "signin" && intent !== "signup") return c.json({ error: "Choose sign up or sign in." }, 400);
    const base = emailLinks?.publicBase ?? new URL(c.req.url).origin;
    let destination: URL;
    try {
      destination = new URL(typeof redirectUrl === "string" ? redirectUrl : "");
      const registered = ["syllabyte://signin", "syllabyte:///signin", ...(emailLinks?.redirectUrls ?? [])];
      const known = registered.some((url) => new URL(url).href === destination.href);
      const expo = emailLinks?.allowExpoGo && destination.protocol === "exp:" && destination.hostname === new URL(base).hostname
        && destination.pathname === "/--/signin" && !!destination.port;
      if (destination.username || destination.password || destination.search || destination.hash || (!known && !expo)) throw new Error("unregistered callback");
    } catch {
      return c.json({ error: "This app's sign-in link is not configured on the server." }, 400);
    }
    if (typeof email === "string") {
      try {
        await auth.requestEmailLink(email, destination.href, base, intent);
      } catch (error) {
        console.error("sending the sign-in link failed:", error);
      }
    }
    return c.json({ ok: true });
  });

  app.get("/api/auth/email-link", (c) => {
    const destination = auth.emailLinkDestination(c.req.query("ticket") ?? "");
    c.header("Cache-Control", "no-store");
    c.header("Referrer-Policy", "no-referrer");
    c.header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'");
    const href = destination?.replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]!);
    return c.html(`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Sign in to SyllaByte</title></head>
      <body style="font-family:system-ui;background:#f2f3f7;padding:48px 24px;text-align:center"><h1>SyllaByte</h1>
      ${href ? `<p>Open the app to finish signing in.</p><a style="display:inline-block;background:#5b3fd6;color:white;padding:16px 24px;border-radius:12px;text-decoration:none" href="${href}">Open SyllaByte</a>${destination?.startsWith("exp:") ? "<p>Keep Expo Go and your development server running while signing in.</p>" : ""}`
        : "<p>This link has expired or was already used. Open SyllaByte to request a new sign-in link.</p>"}</body></html>`, destination ? 200 : 410);
  });

  app.post("/api/auth/verify-link", async (c) => {
    c.header("Cache-Control", "no-store");
    const { ticket } = await json(c);
    const ok = typeof ticket === "string" ? auth.verifyEmailLink(ticket) : null;
    if (!ok) return c.json({ error: "That sign-in link has expired or was already used. Request a new one." }, 401);
    return c.json({ token: ok.token, email: ok.user.email, role: ok.user.role, participant_code: ok.user.participant_code, study_participant: auth.isStudyParticipant(ok.user.id) });
  });

  app.post("/api/auth/request-code", async (c) => {
    const { email } = await json(c);
    // the same answer for every address, so nobody can tell who is enrolled
    if (typeof email === "string") {
      try {
        await auth.requestCode(email);
      } catch (e) {
        console.error("sending the sign-in code failed:", e);
      }
    }
    return c.json({ ok: true });
  });

  app.post("/api/auth/verify", async (c) => {
    const { email, code } = await json(c);
    const ok = typeof email === "string" && typeof code === "string" ? auth.verifyCode(email, code) : null;
    if (!ok) return c.json({ error: "That code didn't work. Ask for a new one." }, 401);
    return c.json({ token: ok.token, role: ok.user.role, participant_code: ok.user.participant_code, study_participant: auth.isStudyParticipant(ok.user.id) });
  });

  // App Review's account (Auth.enableReviewLogin): every other email is turned down, as is everyone when it is off
  app.post("/api/auth/password", async (c) => {
    c.header("Cache-Control", "no-store");
    const { email, password } = await json(c);
    const ok = typeof email === "string" && typeof password === "string" ? auth.verifyReviewPassword(email, password) : null;
    if (!ok) return c.json({ error: "That email and password didn't work." }, 401);
    return c.json({ token: ok.token, email: ok.user.email, role: ok.user.role, participant_code: ok.user.participant_code, study_participant: auth.isStudyParticipant(ok.user.id) });
  });

  // ---- everything below needs a session
  const needUser = async (c: Context<Env>, next: () => Promise<void>) => {
    const header = c.req.header("Authorization") ?? "";
    const token = header.startsWith("Bearer ") ? header.slice(7) : "";
    const user = token ? auth.authenticate(token) : null;
    if (!user) return c.json({ error: "sign in required" }, 401);
    c.set("user", user);
    c.set("token", token);
    await next();
  };
  app.use("/api/rpc/*", needUser);
  app.use("/api/events", needUser);
  app.use("/api/session", needUser);
  app.use("/api/research/*", needUser);
  app.use("/api/courses", needUser);
  app.use("/api/courses/*", needUser);
  app.use("/api/questions/*", needUser);

  app.get("/api/session", (c) => {
    const { id, email, role, participant_code } = c.get("user");
    return c.json({ email, role, participant_code, study_participant: auth.isStudyParticipant(id) });
  });

  app.post("/api/session/logout", needUser, (c) => {
    auth.logout(c.get("token"));
    return c.json({ ok: true });
  });

  /** Deletes the signed-in account and what is the student's own (src/accounts.ts); their sessions end with it. */
  app.post("/api/account/delete", needUser, (c) => {
    deleteAccount(db, uploads.filesDir, c.get("user").id);
    return c.json({ ok: true });
  });

  /** The shared `Api` over HTTP: POST /api/rpc/<method> with { args: [...] }, answered { result }. */
  app.post("/api/rpc/:method", async (c) => {
    const method = c.req.param("method");
    if (!RPC_METHODS.has(method)) return c.json({ error: `unknown method ${method}` }, 404);
    const { args } = await json(c);
    if (args !== undefined && (!Array.isArray(args) || args.length > 8)) return c.json({ error: "args must be an array" }, 400);
    try {
      const user = c.get("user");
      const result = await runner.run(user, c.req.header("X-Visit") ?? null, async () => {
        const out = await callMethod(method, (args as unknown[]) ?? []);
        // the core's download covers the course the request runs on; the student's data is all their courses'
        if (method !== "exportMyData" || !isObject(out)) return out;
        return { ...out, courses: runner.courseExports(user.id, courses.coursesOf(user.id), (id) => courses.get(id)) };
      }, method === "getSitting" && Array.isArray(args) && typeof args[0] === "string" ? args[0] : undefined);
      return c.json({ result: result ?? null });
    } catch (e) {
      // the rules throw plain Errors for things like an unknown id or a locked question
      return c.json({ error: e instanceof Error ? e.message : "failed" }, 400);
    }
  });

  /** The phone's own interaction events (play, seek, sheets), in batches. */
  app.post("/api/events", async (c) => {
    const { events, sent_at } = await json(c);
    if (!Array.isArray(events) || events.length > MAX_EVENTS) return c.json({ error: "events must be an array of at most 200" }, 400);
    const good = events.filter(
      (e): e is ClientEvent => isObject(e) && typeof e.verb === "string" && isObject(e.object) && typeof (e.object as { type?: unknown }).type === "string"
        && JSON.stringify(e).length <= MAX_EVENT_BYTES,
    );
    // a malformed event can never be stored, so its id is acknowledged too: the phone would otherwise send it forever
    const malformed = events.filter((e) => !good.includes(e as ClientEvent) && isObject(e) && typeof e.event_id === "string").map((e) => (e as { event_id: string }).event_id);
    const mine = new Set(courses.coursesOf(c.get("user").id));
    const acked = await runner.run(c.get("user"), c.req.header("X-Visit") ?? null,
      () => trackClientEvents(good, (id) => mine.has(id), typeof sent_at === "number" ? sent_at : undefined));
    return c.json({ accepted: good.length, ids: [...acked, ...malformed] });
  });

  /** The study questionnaire export (plan/study-instruments-plan.md I12): researchers only, every consenting participant. */
  app.get("/api/research/study.csv", (c) => {
    if (c.get("user").role !== "researcher") return c.json({ error: "researchers only" }, 403);
    const participants = runner
      .allStates()
      .filter((s) => s.consent === "research")
      .map((s) => ({ participant_code: s.participant_code, condition: s.condition, study: s.study }));
    return c.body(studyCsv(participants), 200, { "Content-Type": "text/csv; charset=utf-8" });
  });

  /** Every explanation-emphasis choice and the emphasis of every made video (src/emphasis.ts): researchers only. */
  app.get("/api/research/emphasis.csv", (c) => {
    if (c.get("user").role !== "researcher") return c.json({ error: "researchers only" }, 403);
    return c.body(emphasisCsv(db), 200, { "Content-Type": "text/csv; charset=utf-8", "Content-Disposition": 'attachment; filename="syllabyte-emphasis.csv"' });
  });

  /**
   * A support case: a lecture check's emphasis set by a researcher (src/emphasis.ts). Body: { participant_code,
   * course_id, lecture_n, emphasis }. Only that lecture's videos not made yet follow it.
   */
  app.post("/api/research/emphasis", async (c) => {
    if (c.get("user").role !== "researcher") return c.json({ error: "researchers only" }, 403);
    try {
      const { user_id, doc, ...out } = overrideEmphasis(db, ((await c.req.json().catch(() => null)) ?? {}) as Record<string, unknown>);
      // the lecture's videos not made yet are asked for in the new emphasis now, not at the student's next change
      if (courses.courseOf(user_id) === out.course_id) courses.recordVideoNeeds(user_id, doc as DemoState);
      return c.json(out);
    } catch (e) {
      if (e instanceof EmphasisError) return c.json({ error: e.message }, e.status);
      throw e;
    }
  });

  /**
   * Students' error reports (src/reports.ts), researchers only: JSON, or ?format=csv for a spreadsheet. By study code,
   * never by email, so the list can be shared with an instructor as it is.
   */
  app.get("/api/research/reports", (c) => {
    if (c.get("user").role !== "researcher") return c.json({ error: "researchers only" }, 403);
    const rows = allReports(db, (id) => {
      if (id === NO_COURSE) return `${FIX.course.code} ${FIX.course.name} (demo)`;
      const row = courses.get(id);
      return row ? [row.code, row.name].filter(Boolean).join(" ") : id;
    });
    if (c.req.query("format") === "csv") {
      return c.body(reportsCsv(rows), 200, { "Content-Type": "text/csv; charset=utf-8", "Content-Disposition": 'attachment; filename="syllabyte-reports.csv"' });
    }
    return c.json({ reports: rows });
  });

  /**
   * The facilitator's study-clock control (src/clock.ts), researchers only. Body: { participant_code } plus one of
   * { days }, { module } (just past that module's last lecture week) or { reset: true }; no action just reads it.
   */
  app.post("/api/research/clock", async (c) => {
    if (c.get("user").role !== "researcher") return c.json({ error: "researchers only" }, 403);
    const body = (await c.req.json().catch(() => null)) as { participant_code?: string; days?: number; module?: number; reset?: boolean } | null;
    const code = body?.participant_code;
    if (!code || typeof code !== "string") return c.json({ error: "participant_code is required" }, 400);
    try {
      const out = body?.reset
        ? resetClock(db, code)
        : typeof body?.module === "number"
          ? advanceToModuleEnd(db, code, body.module, (id) => courses.fixturesFor(id))
          : typeof body?.days === "number"
            ? advanceClock(db, code, body.days)
            : getClock(db, code);
      return out ? c.json(out) : c.json({ error: "no such participant" }, 404);
    } catch (e) {
      return c.json({ error: (e as Error).message }, 400);
    }
  });

  // ---- uploads (plan/slide-uploads-plan.md)
  const uploadErrors = (fn: (c: Context<Env>) => Promise<Response> | Response) => async (c: Context<Env>) => {
    try {
      return await fn(c);
    } catch (e) {
      if (e instanceof UploadError) return c.json({ error: e.message }, e.status);
      throw e;
    }
  };
  const idOf = (c: Context<Env>) => c.req.param("id") ?? "";
  const fileParts = async (c: Context<Env>, field: string) => {
    const body = await c.req.parseBody({ all: true }).catch(() => ({}) as Record<string, unknown>);
    const raw = (body as Record<string, unknown>)[field];
    const list = (Array.isArray(raw) ? raw : raw ? [raw] : []).filter((f): f is File => f instanceof File);
    return Promise.all(list.map(async (f) => ({ name: f.name, bytes: new Uint8Array(await f.arrayBuffer()) })));
  };

  app.get("/api/courses/mine", (c) => c.json(uploads.myCourse(c.get("user").id)));

  app.get("/api/courses/materials", uploadErrors((c) => {
    const materials = uploads.analyzerMaterials(c.get("user").id).map((file) => {
      const signature = auth.signLink(`preview:${file.id}`, FILE_LINK_MS);
      return { ...file, pages: file.pages.map((page) => ({ ...page, image_url: page.image_url ? `${page.image_url}?${signature}` : null })) };
    });
    c.header("Cache-Control", "private, no-store");
    return c.json({ materials });
  }));

  app.get("/api/material-previews/:fileId/:page", uploadErrors((c) => {
    const { fileId, page } = c.req.param();
    if (!auth.checkLink(`preview:${fileId}`, c.req.query("e"), c.req.query("s"))) return c.json({ error: "This preview link has expired." }, 403);
    const path = uploads.previewPage(fileId, Number(page));
    if (!path) return c.json({ error: "No such page." }, 404);
    return c.body(readFileSync(path), 200, { "Content-Type": "image/jpeg", "Cache-Control": "private, max-age=300" });
  }));

  /** Every course the student is in, with the one they are in now marked: the Home screen's list. */
  app.get("/api/courses", (c) => c.json({ courses: courses.courseList(c.get("user").id) }));

  /** Switches the student to one of their courses; every call after this one runs on that course's state. */
  app.post(
    "/api/courses/:id/activate",
    uploadErrors((c) => {
      const userId = c.get("user").id;
      const id = idOf(c);
      if (!courses.coursesOf(userId).includes(id)) return c.json({ error: "Not your course." }, 404);
      courses.setActive(userId, id);
      return c.json({ ok: true });
    }),
  );

  /** The student has read why their last syllabus could not be read. */
  app.post("/api/courses/syllabus-error/seen", (c) => {
    uploads.seenSyllabusError(c.get("user").id);
    return c.json({ ok: true });
  });

  /** The syllabus (multipart field "syllabus"): the course is created or joined once the worker has read it. */
  app.post(
    "/api/courses",
    uploadErrors(async (c) => {
      const [file] = await fileParts(c, "syllabus");
      if (!file) return c.json({ error: "Choose your syllabus file." }, 400);
      return c.json(uploads.addSyllabus(c.get("user").id, file.name, file.bytes, await fileParts(c, "slides")));
    }),
  );

  /** Slide files (multipart field "files", one or more). */
  app.post(
    "/api/courses/:id/slides",
    uploadErrors(async (c) => c.json({ uploads: uploads.addSlides(c.get("user").id, idOf(c), await fileParts(c, "files")) })),
  );

  app.get(
    "/api/courses/:id/files",
    uploadErrors((c) => c.json(uploads.myFiles(c.get("user").id, idOf(c)))),
  );

  /** A link that opens one of the student's own files in a browser view for a few minutes ({ path }, on this server). */
  app.post(
    "/api/courses/:id/files/:fileId/link",
    uploadErrors((c) => {
      const f = uploads.myFile(c.get("user").id, idOf(c), c.req.param("fileId") ?? "");
      return c.json({ path: `/api/file-links/${f.id}?${auth.signLink(`file:${f.id}`, FILE_LINK_MS)}` });
    }),
  );

  /**
   * A made video's file (video.mp4, poster.jpg, captions.vtt). Like the file links, the signature in the query is the
   * permission: the video player and the image view cannot send the app's token. The server signs these urls into the
   * course it hands each student, for the one video (course, KU, level, emphasis, tone) and no other. The level part is
   * "2" for a balanced casual video (as before either existed), "2-formal" (plan/explanation-emphasis-plan.md D5),
   * "2-academic" or "2-formal-academic" (plan/dialogue-tone-plan.md): src/uploads.ts videoVariant.
   */
  app.get("/api/media/:course/:ku/:level/:name", (c) => {
    const { course, ku, level, name } = c.req.param();
    if (!auth.checkLink(`media:${course}/${ku}/L${level}`, c.req.query("e"), c.req.query("s"))) return c.json({ error: "This link has expired. Open the video again from the app." }, 403);
    const variant = parseVariant(level);
    if (!variant) return c.json({ error: "No such file." }, 404);
    const path = uploads.videoFile(course, ku, variant.level, name, variant.emphasis, variant.tone);
    if (!path) return c.json({ error: "No such file." }, 404);
    return serveFile(c, path, MEDIA_TYPES[extname(name).toLowerCase()] ?? "application/octet-stream");
  });

  /** A made misconception clip's file, signed into the course like a video's (src/courses.ts clipsFor). */
  app.get("/api/media/clips/:course/:item/:choice/:name", (c) => {
    const { course, item, choice, name } = c.req.param();
    if (!auth.checkLink(`clip:${course}/${item}__${choice}`, c.req.query("e"), c.req.query("s"))) return c.json({ error: "This link has expired. Open the clip again from the app." }, 403);
    const path = uploads.clipFile(course, item, Number(choice), name);
    if (!path) return c.json({ error: "No such file." }, 404);
    return serveFile(c, path, MEDIA_TYPES[extname(name).toLowerCase()] ?? "application/octet-stream");
  });

  /** The file behind a link from the route above: no sign-in, the signature is the permission. */
  app.get("/api/file-links/:fileId", (c) => {
    const fileId = c.req.param("fileId");
    if (!auth.checkLink(`file:${fileId}`, c.req.query("e"), c.req.query("s"))) return c.json({ error: "This link has expired. Open the file again from the app." }, 403);
    const f = uploads.uploadedFile(fileId);
    if (!f || !existsSync(f.path)) return c.json({ error: "No such file." }, 404);
    return c.body(readFileSync(f.path), 200, {
      "Content-Type": FILE_TYPES[extname(f.name).toLowerCase()] ?? "application/octet-stream",
      "Content-Disposition": `inline; filename*=UTF-8''${encodeURIComponent(f.name)}`,
      "Cache-Control": "private, no-store",
    });
  });

  app.get(
    "/api/courses/:id/uploads",
    uploadErrors((c) => c.json({ uploads: uploads.uploadViews(c.get("user").id, idOf(c)) })),
  );

  /** The review screen's "Confirm all": { order: [{ lecture_n } | { upload_id, title? }] } in teaching order (V1). */
  app.post(
    "/api/courses/:id/uploads/confirm",
    uploadErrors(async (c) => {
      const { order } = await json(c);
      const ok = (e: unknown) =>
        isObject(e) && (Number.isInteger(e.lecture_n) || (typeof e.upload_id === "string" && (e.title === undefined || typeof e.title === "string")));
      if (!Array.isArray(order) || order.length > 120 || !order.every(ok)) return c.json({ error: "order must be a list of lectures and uploads" }, 400);
      return c.json({ uploads: uploads.confirmUploads(c.get("user").id, idOf(c), order as UploadOrderEntry[]) });
    }),
  );

  /** A check is stuck on a question the worker could not write: { ku_id, tier } is queued again (V4). */
  app.post(
    "/api/questions/retry",
    uploadErrors(async (c) => {
      const { ku_id, tier } = await json(c);
      if (typeof ku_id !== "string" || !["basic", "applied", "advanced"].includes(tier as string)) return c.json({ error: "ku_id and tier are required" }, 400);
      uploads.retryQuestion(c.get("user").id, { ku_id, tier: tier as ItemTier });
      return c.json({ ok: true });
    }),
  );

  // ---- the upload worker (ingestion_agent/worker.py), with its own token
  const needWorker = async (c: Context<Env>, next: () => Promise<void>) => {
    const header = c.req.header("Authorization") ?? "";
    if (!workerToken || header !== `Bearer ${workerToken}`) return c.json({ error: "worker token required" }, 401);
    await next();
  };
  app.use("/api/worker/*", needWorker);

  /** { kinds?: string[] }: a worker that only writes questions keeps checks moving during a long deck job. */
  app.post("/api/worker/claim", async (c) => {
    const { kinds } = await json(c);
    return c.json({ job: uploads.claim(Array.isArray(kinds) ? kinds.filter((k): k is string => typeof k === "string") : undefined) });
  });

  app.get(
    "/api/worker/jobs/:id/file",
    uploadErrors((c) => {
      const f = uploads.fileOf(idOf(c));
      if (!f) return c.json({ error: "this job has no file" }, 404);
      return c.body(readFileSync(f.path), 200, { "Content-Type": "application/octet-stream" });
    }),
  );

  /** A made video's file, before the job's result: the body is the file's bytes. */
  app.put(
    "/api/worker/jobs/:id/files/:name",
    uploadErrors(async (c) => {
      uploads.saveVideoFile(idOf(c), c.req.param("name") ?? "", new Uint8Array(await c.req.arrayBuffer()));
      return c.json({ ok: true });
    }),
  );

  app.put("/api/worker/jobs/:id/pages/:page", uploadErrors(async (c) => {
    uploads.putPreviewPage(idOf(c), Number(c.req.param("page")), new Uint8Array(await c.req.arrayBuffer()));
    return c.json({ ok: true });
  }));

  app.post("/api/worker/jobs/:id/preview", uploadErrors(async (c) => {
    const body = await json(c);
    if (!isObject(body.result)) return c.json({ error: "result is required" }, 400);
    // The larger manifest limit is reserved for preview jobs.
    uploads.completePreview(idOf(c), body.result);
    return c.json({ ok: true });
  }));

  app.post(
    "/api/worker/jobs/:id/syllabus-key",
    uploadErrors(async (c) => {
      const { key } = await json(c);
      if (typeof key !== "string") return c.json({ error: "key is required" }, 400);
      return c.json(uploads.syllabusKey(idOf(c), key));
    }),
  );

  app.post(
    "/api/worker/jobs/:id/result",
    uploadErrors(async (c) => {
      const body = await c.req.json().catch(() => null);
      if (!isObject(body) || !isObject(body.result)) return c.json({ error: "result is required" }, 400);
      uploads.complete(idOf(c), body.result);
      return c.json({ ok: true });
    }),
  );

  app.post(
    "/api/worker/jobs/:id/fail",
    uploadErrors(async (c) => {
      const { error, user_message } = await json(c);
      uploads.fail(idOf(c), typeof error === "string" ? error.slice(0, 2000) : "failed", typeof user_message === "string" ? user_message.slice(0, 500) : undefined);
      return c.json({ ok: true });
    }),
  );

  /** Researcher: put a failed upload job back in the queue. */
  app.post(
    "/api/research/jobs/:id/retry",
    uploadErrors((c) => {
      if (c.get("user").role !== "researcher") return c.json({ error: "researchers only" }, 403);
      uploads.retry(idOf(c));
      return c.json({ ok: true });
    }),
  );

  return app;
}
