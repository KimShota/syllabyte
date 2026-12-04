# Lecture objectives: one coherent goal per video, the lecture covered without repeats

Status: PLAN (2026-12-03), branch `lecture-objectives` from `explanation-emphasis` ca4e07b7. Nothing built.

## Why

Pilot students said some videos are repetitive or too specific. The goal (user, 2026-12-03):

> Each generated video should target one coherent learning objective, while collectively the videos cover the
> lecture's essential concepts, applications, and reasoning tasks. Supporting concepts are included when necessary,
> and redundant or excessively narrow instructional units are consolidated.

A video is made per Knowledge Unit (KU), so the cause is mostly how a lecture is cut into KUs, not how a video is
written.

## What causes it today

1. **The extraction rule asks for small units.** `ku_extractor.SYSTEM_PROMPT` (ku_extractor.py:31-35, used by uploads
   through `deck_kus.UPLOAD_SYSTEM`) says a KU must fit "a 60-90 second narrated video (roughly 150-220 spoken
   words)" and "If a topic needs more than that, split it into multiple narrower KUs". Videos now target ~120 s
   (290 words) and may run to ~150 s (360 words) (plan/explanation-emphasis-plan.md D8). The rule is stale and splits
   ideas that fit one video. "Extract as many well-scoped KUs as the deck naturally supports" pushes the count up.
2. **No step looks at a lecture's KUs together.** After extraction there is `check_kus` (slips) and `clean_deck_kus`
   (ids, prerequisites, cycles). Nothing merges overlaps, folds in narrow units, or checks that the lecture is
   covered. Earlier lectures' KUs are given to the extractor only as possible prerequisites, so a lecture that
   reviews earlier material can make a KU that repeats one.
3. **A video does not know its siblings.** The script writer gets its KU and its prerequisites' titles. It does not
   know what the lecture's other videos teach, so it reaches into them. Live check 2026-12-03 (runs/emphasis-prob):
   all three emphases of `ku-clt-statement` worked the MGF proof, which is the next KU, `ku-clt-mgf-proof`.

### Example: Probability Ch9 (Bert pilot deck, runs/seq-prob/course/kus.json)

13 KUs from 12 slides.

| Problem | KUs |
|---|---|
| Same slides, overlapping content | `clt-statement` and `clt-mgf-proof` (both slides 8-9); `lln-to-clt` and `lln-examples` (both slide 7) |
| Too narrow | `zero-variance`: a lemma used once, in the correlation proof. `lln-examples`: two worked cases of the weak LLN |
| Repeated idea | `lln-to-clt` and `clt-statement` both build the standardized sum |

What this plan would aim for (illustrative; the plan step decides): 9 units.

| Unit | Type | Folds in |
|---|---|---|
| Markov's inequality | concept | |
| Chebyshev's inequality, with its bound example | concept | |
| Correlation: \|ρ\| ≤ 1, and ρ = ±1 exactly for lines | reasoning (proof) | zero variance, as its supporting step |
| Convergence in probability | concept | |
| Weak law of large numbers, with proportion and die examples | concept | lln-examples |
| From LLN's 1/√n fluctuations to the CLT | concept | lln-to-clt + clt-statement |
| Why the CLT holds (MGFs) | reasoning (proof) | |
| Approximating a binomial: normal or Poisson? | application | normal-approx-binomial + poisson-approx-binomial |
| Normal approximation of a sample mean | application | |

## Design

### L1. Units are learning objectives (KU fields)
`KnowledgeUnit` (common/models.py) gains optional fields, so old courses still load:

| Field | What |
|---|---|
| `objective` | one sentence, "After this video you can ...", one main verb (state, explain why, prove, compute, choose, trace) |
| `unit_type` | `concept` (what it is and why it holds), `application` (use it on a problem), `reasoning` (a proof, comparing methods, finding the error) |
| `covers` | the ideas, results and examples this video teaches (short phrases) |
| `supporting` | ids of KUs it may recall in one line, not teach (prerequisites, or a folded lemma's statement) |
| `excludes` | what it leaves out because another unit teaches it: `[{"what": "the MGF proof", "unit": "ku-clt-mgf-proof"}]` |

`kind` (concept/procedure, which picks the instructional sequence) stays. `unit_type` is what the lecture's set must
balance; `reasoning` maps to `kind="concept"`, `application` to `"procedure"`, unless the planner says otherwise.

### L2. A lecture-plan step after extraction
New `plan_lecture(kus, deck, earlier)` in `curriculum_alignment_agent/lecture_plan.py`, called in
`extract_deck_kus` after `check_kus` and before `clean_deck_kus` (so ids and prerequisites are cleaned after merges).
One model call per lecture sees the whole deck, the candidate KUs and earlier lectures' KUs, and returns:

1. **The lecture's essentials**: its key concepts, applications and reasoning tasks, each with its slides.
2. **The final units**, each with the L1 fields and `from`: the candidate ids it was made from.
3. **Where each essential is taught** (unit id), and why any slide is left out (title, outline, admin, a repeat of an
   earlier lecture).
4. **Syllabus outcomes this lecture addresses** (O2): each quoted from the syllabus, with the units that teach it, or
   `uncovered` with a reason when the slides touch it but no unit teaches it. Empty when the syllabus lists no
   outcomes. The syllabus text already reaches extraction (`deck_kus.py`, `=== SYLLABUS ===`); no new parser.

Its rules, in the prompt:
- **Merge** two candidates that share an objective, or teach the same result from the same slides.
- **Fold** an example, a special case, a corollary, or a lemma used by one unit into the unit that uses it (an
  example goes in `covers`; a lemma's statement goes in `supporting` or `covers`, its own proof only if the lecture
  proves it).
- **Keep separate** a reasoning task with real content of its own (a proof the slides work through, a method
  comparison): a student who wants the result should not have to sit through the proof.
- **Split** only when one objective cannot be taught in ~150 s (360 words) at Level 2.
- **Don't repeat earlier lectures** (O3): material an earlier unit teaches becomes a prerequisite, not a unit, and no
  "review" unit is made. A lecture that only reviews has no new units for it. What the slides add to an old idea (a
  new condition, a new form) is new material, folded into the new unit that uses it.
- **Cover the lecture**: every essential is some unit's objective or in its `covers`.
- **Slides are the source; syllabus outcomes are a check** (O2): never make a unit for an outcome the slides do not
  teach; record it as `uncovered` instead. Course-wide outcomes that belong to other lectures are not listed.

### L3. Code checks on the plan (deterministic; a failure asks the model once more with the problems, then the
plan is kept with flags, as other steps do)
- Every slide is cited by a unit or listed as left out, with its reason.
- Every essential names an existing unit; every unit's `from` names candidates that exist.
- No two units have the same slide set unless one is the other's `reasoning` unit.
- `excludes` and `supporting` name units of this lecture or earlier ones, not themselves.
- The objective is one sentence; a second "and" between verbs is flagged (two objectives).
- Each listed outcome is found in the syllabus text (normalised match) and names units of this lecture; `uncovered`
  outcomes are kept as flags in the lecture's plan record for the instructor, not errors.
- A unit's `covers` has at most 6 entries (a problem, sent back): one ~2 minute video teaches a handful of things.
  (Replaced the units-per-slide band after step 4: CS decks gave 0.15-0.27 units a slide even before, lecture notes
  0.9, so the band said nothing.)
- Prerequisites are remapped through merges (a prerequisite on a merged-away id points to the unit that took it).

### L4. Fix the extraction prompt
`SYSTEM_PROMPT`'s size rule: "fully taught in a ~2 minute video (up to ~150 s when the content needs it)"; drop
"split it into multiple narrower KUs"; "as many as" becomes "the fewest units that cover the lecture, each one
objective". The CLI path (`extract_kus_from_deck`) gets the same text, so benchmarks match uploads.

### L5. Videos keep to their objective
- The storyboard brief and the picture brief get `objective`, `covers`, `supporting` and `excludes`. The writer
  states the objective in the opening line (today's "objective" step), teaches what `covers` lists, recalls a
  `supporting` unit in one line at most, and says nothing from `excludes` beyond one pointer ("the proof is its own
  video").
- The critic checks the same and flags: a step from `excludes`, a `supporting` unit taught at length, an objective
  not reached (issues starting "scope:"). The live video job skips the critic (video_job.py skip_critic), so this
  is for benchmarks and step 5's report; the writer's brief is what keeps live videos in scope.
- Built (step 3): `models.scope_lines(ku, "video" | "questions" | "critic")`, "" for a unit without the fields, used
  by `build_script_prompt` (so both storyboard paths and the snapshot picture program), the critique prompt, the
  bank, question and video-question prompts; the picture and example planners get the objective and `excludes`
  (their cache keys change only for planned units).
- Question banks (`write_ku_bank`) get `objective` and `covers`, so pre-check items test this unit and not a
  sibling's.
- Later, not in the first build: skip the prerequisite recap when the previous unit in the lecture's order is that
  prerequisite (videos are shared by level and emphasis, so this uses the lecture's unit order, not a student's feed).

### Switch: SYLLABYTE_LECTURE_PLAN
On by default. `off` (also `0`, `false`, `no`) makes upload extraction use the pre-plan prompt
(`ku_extractor.LEGACY_SYSTEM_PROMPT`, identical to 7cc094b8) and skips `plan_lecture`; units then have no objective
fields, so every brief is today's. Read at each extraction: set it in the worker's environment and restart the
worker. Not covered by the switch: the extraction retry for a degenerate answer (a fix), and units already stored
(they keep what they have). Like SYLLABYTE_BEATS and SYLLABYTE_PICTURES, it is how a release is turned back without
reverting code.

### L6. What does not change
- Existing courses: their KUs, ids, banks, levels and videos stay. Only lectures uploaded after this ships are planned.
  Pilot data dirs are never re-extracted (DO NOT TOUCH).
- The app and server: KU JSON passes through (`deckResult` stores it, `videoPayload` sends `found.ku`), so new fields
  reach the worker without server changes. One server change (step 2): `deckResult` keeps the deck job's
  `lecture_plan` record (merges, slides left out, outcomes, flags) in the deck's `result_json`; nothing shows it yet. The app shows `short_title`; it could show `objective` under it later.
- Levels (pre-check) and emphasis (student) are unchanged.

## Build order (each a commit with its tests)

1. **Models + prompt**: L1 fields (optional), L4 prompt text. Tests: old kus.json still loads; prompt has no 60-90 s
   rule.
2. **Plan step**: `lecture_plan.py` (schema, prompt, L3 checks, merge remap), called from `extract_deck_kus`.
   Tests with no model calls: merge remaps prerequisites; an uncovered slide is flagged; duplicate slide sets flagged;
   `from` naming an unknown id refused; a review-only lecture gives no units.
3. **Video and bank briefs**: L5 fields into storyboard, picture brief, critic, bank writer. Tests: briefs carry the
   fields; a KU without them gives today's brief exactly.
4. **Offline comparison** (API spend; only with the user's OK; about $0.30-0.50 per lecture): re-extract copies of
   the pilot decks (Probability Ch9, Analysis 2 Ch3, Calculus, Stacks, QuickSort) into `runs/lecture-plan/`. Report
   per lecture: units before/after, slide coverage, overlapping pairs, objectives that read as two, and the merges
   made. The user reads the unit lists before step 5.
5. **Live check** (API spend; user's OK): one lecture's videos at L2, balanced (Ch9: ~9 videos, ~$1.20), checked for
   overlap between videos (lines and pictures repeated across them) and for each video keeping to its objective.

## Measures (step 4 and 5 report)
- Units per lecture, and per content slide.
- Coverage: essentials with a unit; slides cited or left out with a reason (target 100%).
- Redundancy: unit pairs sharing all their slides; video pairs whose narration overlaps (shared 4-word phrases over
  10%).
- Narrowness: units whose `covers` is a single example or special case.
- The critic's new scope verdict per video.

## Costs and effects
- One more model call per lecture at upload (~$0.10-0.30), after extraction; upload takes ~30-60 s longer.
- Fewer units per lecture means fewer pre-check questions and fewer videos per student: cheaper and faster to make.
- Research: the unit of analysis is still the KU; this changes how KUs are cut. One line in the proposal's methods
  (units are learning objectives, consolidated per lecture). Check with the IRB only if the pre-check length per
  lecture changes enough to matter (it gets shorter).

## Step 4 results (2026-12-03, runs/lecture-plan, scripts/lecture_plan_compare.py; ~$5.7 in all)

Before -> after, with the final rules (784c92f5, a7bc5c55): Probability Ch9 13 -> 11, Analysis 2 Ch3 9 -> 9,
Stacks 11 -> 9, QuickSort 8 -> 7; Calculus 8 -> 6 under the earlier rules (rerun stopped: API credit ran out).
Every slide accounted for in every lecture; Ch9's two same-slide pairs gone; slip corrections carried through.

What the runs changed:
- Ch9 run 1 lost the correlation result (slides 4-5) while the slide check passed: essentials are now listed slide
  by slide from the deck, and the planner may add a unit no candidate seeds (slip-checked) (a7f1dd54).
- "The fewest units" over-consolidated the CS decks (Stacks 6 units, one spanning 15 slides; QuickSort's in-place
  partition folded into the MergeSort comparison): units now fit one ~2 minute video, separate methods stay
  separate, covers is at most 6 (sent back), and the units-per-slide flag is gone (784c92f5).
- One QuickSort extraction returned one unit citing no slide: such an answer is asked for once more (a7bc5c55).
- The planner rarely merges (the extraction prompt does most of it); it adds the essentials, links, leave-outs,
  outcomes, and a split or a missed unit now and then.
- About a third of objectives trip the "two objectives" flag, mostly "state X and prove/use it": kept as a flag.

## Step 5 results (2026-12-04, Probability Ch9, runs/lecture-plan/prob-ch9/videos-L2, scripts/lecture_videos.py)

11 videos at L2, balanced, made as the worker makes them: 94-116 s, $0.17-0.34 each, $2.43 in all.
- Overlap between videos: none. The most two videos share is 2% of their 4-word phrases (catchphrases and "p times one
  minus p"); the CLT statement no longer works the MGF proof (runs/emphasis-prob did, in all three emphases).
- Keeping to the objective (critic, "scope:" issues; the critic is strict and has no baseline here): 10 of 11 videos
  only partly reach their objective. Proof units assert a step instead of deriving it (WLLN: Var of the mean = σ²/n
  stated; MGF proof: the product step in words) or stop short of the conclusion; applications leave the final number
  uncomputed (Poisson P(X=1), normal approx P(X<=22)); three re-teach a recall-only unit for a few beats (Chebyshev
  re-explains Markov). No video strayed into another video's content.
- So the units are cut right; what is left is depth inside a video: a "prove" objective in ~110 s at L2.
- Fix (15e2c7ac, 15a3e330): a planned unit's video brief says what reaching its objective takes, ahead of "key steps
  only": proofs state their conditions, show every step with its reason and end on the conclusion; applications state
  the formula in general and compute the final number; concepts are stated in general with their conditions; the
  pause is answered with the result; one worked example is enough (writer and critic). Remade (videos-L2-v2, -v3):
  WLLN now derives Var = σ²/n and concludes; Poisson states e^-λ λ^k/k!, checks the condition and computes 0.1353,
  0.2707 (critic: "the objective is reached"); convergence in probability states the definition for every ε;
  Chebyshev computes the 5/9 band. ~$1.6 for the remakes.

## Open questions (for the user)
- O1. DECIDED (user, 2026-12-03): essential proof and derivation units are made at all three levels, like every
  other unit; no level gating. Only a proof the lecture treats as essential gets its own `reasoning` unit; a minor one
  is folded into the unit it supports (`supporting` / `covers`) or left out.
- O2. DECIDED (user, 2026-12-03): slides are the source; the syllabus's stated outcomes are a check. The planner maps
  the outcomes this lecture addresses to its units and flags any it touches but does not teach; it never invents a
  unit to fill a gap. No outcomes in the syllabus: no change.
- O3. DECIDED (user, 2026-12-03): prerequisite links only, no review units. The video may name the earlier unit in
  one line ("builds on ..."); anything the slides add to the old idea goes in the new unit that uses it.
