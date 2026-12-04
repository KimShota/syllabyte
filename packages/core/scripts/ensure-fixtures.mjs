// packages/core/fixtures/*.json is the demo course, generated from a real course's slides and gitignored, but
// src/fixtures.ts imports it, so Metro cannot bundle the app without it. A cloud build (EAS) only has git's files.
// This writes an empty stand-in for each file that is missing, so a build bundles; it never touches a file that
// exists, so on the laptop it does nothing. An installed build only talks to the study server and never shows the
// demo course (apps/mobile/src/data/backend.ts), so the empty course is never seen, and no course material ends
// up inside the app.
import { existsSync, mkdirSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const dir = join(resolve(dirname(fileURLToPath(import.meta.url)), ".."), "fixtures");

const emptyCourse = { id: "demo", code: "", name: "", lectures: [], kus: [], topics: [] };
const stand_ins = {
  "course.json": emptyCourse,
  "bank.json": [],
  "items.json": [],
  "videos.json": [],
  "slides.json": {},
};

mkdirSync(dir, { recursive: true });
for (const [file, value] of Object.entries(stand_ins)) {
  const path = join(dir, file);
  if (existsSync(path)) continue;
  writeFileSync(path, JSON.stringify(value));
  console.log(`ensure-fixtures: wrote an empty ${file}`);
}
