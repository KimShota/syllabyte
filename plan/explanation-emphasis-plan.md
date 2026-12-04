# Explanation emphasis: a student's choice of intuition, balanced or formal detail

Status (2026-12-03): steps 1-4 BUILT on branch `explanation-emphasis` (from `precheck-short` 7e3ceb31, which carries
instructional-sequences and term-glossary): core dd9a1611, server 5e079bd7, pipeline 3d73b75a, mobile (this commit).
Not pushed, not merged. Step 5 run 2026-12-03 on Probability Ch9 (runs/emphasis-prob, ku-clt-statement, L2, critic
on): balanced 266 words / 110 s, intuition 255 / 111 s, formal 286 / 127 s, all "target"; critic 6/6/6 with VA 5-6
for each. It found two bugs, both fixed with tests: an extra intuition snapshot in a part that ends on the wrong idea
(ce90b1bc), and the over-band trim passing over the wrong idea's snapshot (any emphasis; next commit). The mobile screen was checked in the web build
on the in-app mock (first visit, pick, continue into the check, next lecture preselected); not yet on a phone.

## What and why

Before each lecture's pre-check, the student picks how that lecture's videos explain things:

| Option (label) | What changes in the video |
|---|---|
| More intuition | more pictures, analogies and concrete cases; symbols come after the idea is clear |
| Balanced (recommended) | today's videos, unchanged |
| More formal detail | precise definitions, notation, intermediate steps with their reasons (in CS: code traces, invariants, complexity) |

Two separate settings now shape a video:

| | Set by | Controls |
|---|---|---|
| level (L1-L3, per KU) | the pre-check | how advanced the content is (sequence.py) |
| emphasis (per lecture) | the student, before that lecture's check | how it is explained: intuition vs formal detail |

The choice comes **before** the check so a KU's video can start the moment the check settles that KU's level
(`questions_on_demand`, assemble.ts:34): videos are made while the student is still answering.

The choice is made **per lecture** (user, 2026-12-03, replacing an earlier per-course lock): students only know what
they want after watching some videos, and lectures differ (proof-heavy vs conceptual). It is fixed once that lecture's
check starts, so every video of one lecture has one emphasis. Videos already made keep theirs.

Name: `emphasis` everywhere in code. (`style` is taken: it already means dialogue vs narration in the pipeline.)

### Research framing (not "learning styles")

Learner control over depth and formality, logged per video as a time-varying covariate. The paper does not claim that
matching emphasis to preference improves learning (the meshing hypothesis has no support). Free analyses: switching
between lectures (an engagement signal), and level/emphasis pairs (e.g. low-level students who chose formal detail).

Not the dropped "format learner control" (dialogue vs single narrator, dropped 2026-12-03): every video stays a dialogue.

## Design

### D1. Where the choice lives
On the lecture's **sitting**: `SittingState.emphasis: "intuition" | "balanced" | "formal"`, set when the check starts.
A sitting without one (made before this ships) counts as balanced. The student's last choice is the emphasis of their
most recently started sitting in the course.

### D2. Fixed once the check starts
- `setSittingEmphasis(id, emphasis)` (core API, so mock and server alike) sets it while the sitting has no answer;
  after the first answer, or once it ended, it throws. The app never starts a check without one; a check answered
  without one (an older app build) counts as balanced rather than being refused.
- Researcher override, for support cases only: `POST /api/research/emphasis` `{user_id, course_id, lecture_n, emphasis}`
  changes the emphasis for that lecture's videos not yet requested and records an event (old, new, time).
- Event `emphasis_chosen {course_id, lecture_n, emphasis, same_as_last}` in the research log. study.csv gets the
  emphasis per sitting and per video; `exportMyData` includes it.

### D3. When it is asked
- The lecture page's pre-check Start (PrecheckGate) opens the emphasis screen, then the check. Every other way into a
  lecture check (quiz/index) goes through the same screen.
- Every lecture, every time: one tap when the student keeps the preselected last choice.
- Week-0 baseline (if ever re-enabled) asks too; its choice covers the lectures it sets.

### D4. Which emphasis a video gets
- A KU's video takes the emphasis of the sitting that set its level: its own lecture's check. A review question in a
  later check does not change it (`made` already pins a KU's video once requested).
- `VideoRequest` (core videoRequests.ts) carries `emphasis` from that sitting (none -> balanced).

### D5. Videos are keyed by emphasis
- `video_requests` and `videos` get a column `emphasis TEXT NOT NULL DEFAULT 'balanced'` and the primary key becomes
  `(course_id, ku_id, level, emphasis)`. SQLite cannot change a primary key, so db.ts rebuilds both tables (rename,
  create, copy, drop: the pattern jobs already uses at db.ts:305). Existing rows become `balanced`, which is what they
  are (balanced = today's prompts).
- Job target id `ku|level|emphasis`; a two-part id (a job queued before the upgrade) parses as balanced.
- Files: balanced stays at `videos/<course>/<ku>/L<level>` (no moves); others at `L<level>-<emphasis>`.
- Media URL `/api/media/:course/:ku/:variant/:name`, variant `2` or `2-formal`; the signer covers the same path.
- `fixturesFor` picks the row matching the student's level AND the emphasis of the KU's sitting. Beside `made[ku]`
  (a level, unchanged), the course doc keeps `made_emphasis[ku]` (missing = balanced), so a KU's video never changes
  once made.
- Classmates share a video only at the same level and emphasis. Most courses have one student, so cost barely changes.

### D6. Pipeline
- `videoPayload` adds `emphasis`. `run_video_job` passes it to `make_video(..., emphasis=...)`
  -> `write_storyboard` -> `write_storyboard_planned` -> `sequence.choose`; the critic gets it too. The work dir
  includes it only when not balanced. The local CLI (`scripts/video_jobs.py`, `video_jobs.video_key`) makes balanced
  videos only and is unchanged.
- `sequence.choose(level, ku, emphasis="balanced")`: balanced returns today's Sequence unchanged. The others adjust it:

  | | More intuition | More formal detail |
  |---|---|---|
  | Initiate / Deliver 1 | +1 snapshot (band); a concrete case or analogy before any symbol | Deliver 1 states the definition and its conditions precisely, with notation |
  | Deliver 2 | the worked example keeps the essential equation or step, but each step is tied to the picture; fewer symbolic steps | every intermediate step shown with its reason; CS: a trace, the invariant, the cost |
  | `language` | plain words first, then the symbol | the course's notation, named once |
  | length | target ~120 s, up to ~150 s when needed (D8) | same |

  Emphasis mainly moves time between parts; it never drops the KU's essential content.
- `Sequence.name` gets the suffix (`L2-concept-refute+formal`), so records and reports show it.
- The critic is told the emphasis and checks two things: the emphasis shows, and the essential result (the KU's key
  equation or step) is still stated. A video that drops it fails the critique like any other content error.
  App video jobs skip the critic (cost, finalize-app 2bf219a6), so this runs in benchmarks and test runs only; in
  the app the length is recorded by word count (D8).
- Per-video records (`<work-dir>/records`) and `scripts/video_records.py` show emphasis.

### D8. Length: target ~120 s, up to ~150 s when the content needs it (user, 2026-12-03, all three emphases)
Videos run at about 2.4 spoken words a second (runs/seq-prob: 320-366 words gave 131-154 s), so ~120 s is
~290 words (today's `LENGTH_CAP_WORDS`, storyboard_plan.py:322) and ~150 s is ~360 words.

- Today: a first script over 290 words is rewritten once, and the rewrite is kept **whatever its length** (no ceiling).
- New: `LENGTH_TARGET_WORDS = 290`, `LENGTH_MAX_WORDS = 360`.
  - First script <= 290: kept (as today).
  - Over 290: rewritten once (as today). The rewrite prompt says: aim for 290; go past it, up to 360, only for content
    the KU needs at this level and emphasis (a derivation step, a trace step, a condition), never for repetition,
    banter or a longer recap. The rewrite is kept if <= 360.
  - Rewrite still over 360: one trim pass at the hard cap of 360 (it names the longest lines, as `too_long` does).
    If that still fails, the video is kept and flagged (a failed video costs more than a long one).
- The critic's rubric (benchmarks and test runs; app jobs skip the critic) says over 290 words is right only for
  needed content and calls repetition, banter or recap padding: a fault in its score, not a re-run.
- `script.sequence` records `emphasis`, `words` and `length` ("target", "over_target", "over_max":
  storyboard_plan.length_verdict).
- Per-video records show word count, seconds, and whether it went past the target, by emphasis. If formal videos
  often run long, that is the evidence to revisit the target.
- This also adds a ceiling for balanced videos, which had none. That is the only change to balanced videos.

### D7. The screen (mobile)
From the mockup the user drew (2026-12-03), with changes:
- Title names the lecture; under it: "Applies to this lecture's videos. You can choose again next lecture."
- Labels: More intuition / Balanced (recommended) / More formal detail; descriptions say "equations or code" so they
  fit math and CS courses.
- The last choice is preselected and marked "Same as last time"; Continue starts the check. The first lecture has
  nothing preselected and Continue is disabled until one is picked.
- Drop the "Illustrative preference screen" footer. The "Your selection" summary is optional: keep it only if it fits a
  phone screen without scrolling.
- The lecture page shows the lecture's emphasis after its check started (read-only).

## Build order (each a commit, tests with it)

1. core: `SittingState.emphasis`, `setSittingEmphasis(id, emphasis)` (open until the first answer, fixed after), last
   choice, `made_emphasis[ku]` beside `made` (missing = balanced), `emphasis_chosen` event,
   `VideoRequest.emphasis`. Tests: fixed after start, request takes the sitting's emphasis, review does not change it,
   missing -> balanced, last choice.
2. server: table rebuild migration, requests/jobs/target id/videoDir/media route/fixturesFor by emphasis, start route,
   researcher override, study.csv + exportMyData columns. Tests: migration on a copy of an old DB (rows become balanced),
   sharing only at same level + emphasis, 409 after start, override event.
3. pipeline: `sequence.choose(..., emphasis)`, prompt + critic text, payload -> make_video, cache key, records.
   Length (D8): target 290 / max 360 words, rewrite prompt, trim pass, critic length verdict, record fields.
   Tests: balanced sequence is identical to today's; intuition/formal change the right parts; <= 290 kept, 291-360
   rewrite kept, > 360 trimmed, still over kept + flagged.
4. mobile: emphasis screen before every lecture check (last choice preselected), emphasis on the lecture page.
5. Live check (only with the user's OK; API spend): one KU at L2 in all three emphases, about $0.55, on a copy.

## Safety

- The migration runs when a server opens its DB. **Never start this branch's server on data/pilot, data/katsuki-pilot,
  data/iva-pilot, data/ayberk-pilot, data/sadidzhan-pilot or data/bert-pilot** (DO NOT TOUCH). Test on copies.
- The API on the droplet needs a redeploy before participants get this (with the TestFlight build).

## Outside the code (the user's)

- IRB: a new question that collects data, asked every lecture; the protocol was revised 2026-11-20. Check whether this
  needs an amendment.
- Proposal: one methods line (learner-chosen emphasis per lecture, logged per video as a covariate). It departs from
  the proposal; small.

## Decisions

- 2026-12-03 (user): asked before the check, so videos generate during it.
- 2026-12-03 (user): chosen per lecture, last choice preselected (replaces a per-course lock).
- 2026-12-03 (user, O1): ~120 s target for all three emphases, up to ~150 s when added instructional content
  genuinely needs it (D8).
- The live check (build step 5) also checks length: the three videos' seconds and the critic's length verdicts.
- 2026-12-04 (user): the picker can be switched off in case it proves unnecessary: server setting
  `SYLLABYTE_EXPLANATION_EMPHASIS=off` (also `0`, `false`, `no`; read at server start, so restart it), carried as
  `CourseConfig.explanation_emphasis = false`. Off: `emphasis_open` is false, so the app goes straight to the first
  question (it already does this whenever the server says the picker is not open: no app build needed); a new choice is
  refused ("switched off"); a check with no choice makes balanced videos, which are the pre-feature videos. Choices
  already made are kept (shown on the lecture page and followed by their videos), and a researcher's override
  (`POST /api/research/emphasis`) still works. Videos made in an emphasis stay. Turning it back on restores the picker for
  checks not started.
