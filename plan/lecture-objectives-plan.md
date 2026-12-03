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

Its rules, in the prompt:
- **Merge** two candidates that share an objective, or teach the same result from the same slides.
- **Fold** an example, a special case, a corollary, or a lemma used by one unit into the unit that uses it (an
  example goes in `covers`; a lemma's statement goes in `supporting` or `covers`, its own proof only if the lecture
  proves it).
- **Keep separate** a reasoning task with real content of its own (a proof the slides work through, a method
  comparison): a student who wants the result should not have to sit through the proof.
- **Split** only when one objective cannot be taught in ~150 s (360 words) at Level 2.
- **Don't repeat earlier lectures**: material an earlier unit teaches becomes a prerequisite, not a unit. A lecture
  that only reviews has no new units for it.
- **Cover the lecture**: every essential is some unit's objective or in its `covers`.

### L3. Code checks on the plan (deterministic; a failure asks the model once more with the problems, then the
plan is kept with flags, as other steps do)
- Every slide is cited by a unit or listed as left out, with its reason.
- Every essential names an existing unit; every unit's `from` names candidates that exist.
- No two units have the same slide set unless one is the other's `reasoning` unit.
- `excludes` and `supporting` name units of this lecture or earlier ones, not themselves.
- The objective is one sentence; a second "and" between verbs is flagged (two objectives).
- Count is in a band set by the deck: soft flag outside ~0.4-1.0 units per content slide (Ch9 today: 1.08).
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
  not reached.
- Question banks (`write_ku_bank`) get `objective` and `covers`, so pre-check items test this unit and not a
  sibling's.
- Later, not in the first build: skip the prerequisite recap when the previous unit in the lecture's order is that
  prerequisite (videos are shared by level and emphasis, so this uses the lecture's unit order, not a student's feed).

### L6. What does not change
- Existing courses: their KUs, ids, banks, levels and videos stay. Only lectures uploaded after this ships are planned.
  Pilot data dirs are never re-extracted (DO NOT TOUCH).
- The app and server: KU JSON passes through (`deckResult` stores it, `videoPayload` sends `found.ku`), so new fields
  reach the worker without server changes. The app shows `short_title`; it could show `objective` under it later.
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

## Open questions (for the user)
- O1. Reasoning units (proofs) at Level 1: make them at L1, or show them only from L2? Today every KU gets a video at
  the student's level.
- O2. Should the planner see the syllabus's stated learning outcomes as a list to cover (when the syllabus has one),
  or only the slides?
- O3. A lecture that both reviews earlier material and adds to it: a short "review" unit, or only prerequisite links?
