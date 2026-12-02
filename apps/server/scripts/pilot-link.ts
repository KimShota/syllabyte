// A pilot session's sign-in link for Expo Go: scanning it opens the app on Metro and signs in, with no email step.
//   SYLLABYTE_DB=data/pilot/syllabyte.db npm run pilot-link -- <email> <laptop-ip> [hours]
// The email must be on the allowlist. The link works once and expires after [hours] (default 48). It prints the
// exp:// link; scripts/pilot_qr.py turns it into a QR page.
import { createHash, randomBytes } from "node:crypto";
import { normalizeEmail } from "../src/auth";
import { openDb } from "../src/db";

const db = openDb(process.env.SYLLABYTE_DB ?? "data/syllabyte.db");
const [rawEmail, ip, hoursArg] = process.argv.slice(2);
if (!rawEmail || !ip) {
  console.error("usage: npm run pilot-link -- <email> <laptop-ip> [hours]");
  process.exit(1);
}
const email = normalizeEmail(rawEmail);
if (!db.prepare("SELECT 1 FROM allowlist WHERE email = ?").get(email)) {
  console.error(`${email} is not on the allowlist: npm run allowlist -- add ${email}`);
  process.exit(1);
}
const hours = Number(hoursArg ?? 48);
const redirect = `exp://${ip}:8081/--/signin`;
const ticket = randomBytes(32).toString("base64url");
const now = Date.now();
db.prepare("INSERT INTO login_links (token_hash, email, redirect_url, intent, created_at, expires_at) VALUES (?, ?, ?, 'signin', ?, ?)")
  .run(createHash("sha256").update(ticket).digest("hex"), email, redirect, now, now + hours * 3600_000);
console.log(`${redirect}?ticket=${ticket}`);
