# Instructional sequences by level: plan

Branch `instructional-sequences`, from main e6eeab09 (2026-12-03), in the worktree `../syllabyte-pilot-fixes`
(the main checkout `syllabyte/` stays on main because live Metro and server processes run from it).

## Goal

Today every video has the same moves in the same order: hook, objective, a confident wrong answer refuted, a
worked example (full at L1, key steps at L2, replaced by a "what if" at L3), restatement. The levels differ mostly
in wording and in the second Deliver segment. The change is to give each level its **own sequence of moves**
inside the same five slots, so the peer's job changes with the level:

| Stage | L1 Foundations (Remember/Understand) | L2 Core (Apply/Analyze) | L3 Advanced (Evaluate/Create) |
|---|---|---|---|
| Prepare | Brief goal + prerequisites and a concrete case | Brief goal embedded in a familiar problem | Brief goal embedded in a challenge |
| Initiate | Build intuition | Predict an approach | Choose a strategy |
| Deliver 1 | Explain the concept | Correct the misconception, if relevant | Compare approaches |
| Deliver 2 | Fully worked example | Partially worked example | Concise worked reasoning |
| End | Understanding check | Application check | Transfer check |

Every video now **opens with a brief goal** (the explainer's one-sentence objective, the first line), so students
know what the video is about before anything else; the peer's question about the case, problem or challenge
follows it. This replaces the old hook-first opening (hook, then objective in Initiate). The peer's role by level:
L1 asks foundational questions; L2 predicts an approach, which is the wrong idea when the KU has one, corrected at
the start of Deliver 1; L3 picks a strategy that is then compared with the KU's `alternative`.

The five slots, the dialogue format, the picture pipeline and the video length stay as they are.

## How a sequence is chosen

A small rule table in code, not the LLM, picks the moves. Inputs:

1. **Level** (1-3), from the pre-check, as now.
2. **What kind of KU it is**: `concept` (definition, theorem, relationship) or `procedure` (algorithm, method,
   derivation). New field, written by the KU extractor.
3. **What the KU has to work with**: a common misconception (`misconception`, "" when there is no real one) and
   another method to compare with (`alternative`, "" when none). New fields.
4. **Prerequisites**, as now.

Rules:

- **Misconceptions are conditional.** A confident wrong answer appears only at L2/L3 and only when the KU has a
  real one. With none, L2 Deliver 1 becomes "the peer's partial answer, refined with the reason".
- **No confident wrong answer at L1.** The peer asks the naive "why can't we just...?" question and the explainer
  answers it straight away (your binary-search example). See decision D1.
- **Procedures teach first.** For `procedure` KUs, L1 and L2 show the example before any problem, because
  problem-first gives no gain for procedural fluency (Kapur & Roll). L3 flips to "problem first, then a compact
  example" (Reisslein et al. 2006).
- **L3 keeps a worked resolution.** It is never left as an open "what if": the 2-3 step answer gives the viewer
  feedback (Chen, Kalyuga & Sweller 2015).
- **L3 compares with `alternative`** when the KU has one, otherwise it challenges an assumption or boundary case.
- **Every video ends on the correct idea**, and with a learner response: the existing in-video quick check, now
  worded by level.

Each video's record keeps which sequence was used and why (level, kind, misconception yes/no, alternative yes/no),
so it can be audited and reported in the paper.

## Steps

### 1. KU fields
- `packages/common/syllabyte_common/models.py`: `KnowledgeUnit` gets `kind` ("concept" | "procedure"),
  `misconception` and `alternative`, all defaulting to None so old decks still load. None means "not known yet":
  kind is then treated as concept, and at L2/L3 the writer stages a misconception as before. "" means "none worth
  staging".
- `packages/curriculum_alignment_agent/curriculum_alignment_agent/ku_extractor.py`: the extractor writes them. The
  misconception must be one a student of this course would really have, stated with what holds instead; "" is
  the expected answer when there is none.
- `scripts/backfill_ku_sequence_fields.py` for existing decks: dry run by default, `--write` to save. Needs API
  credit.
- Tests: old KU JSON loads; the extractor schema includes the fields.

### 2. The sequence table
- New `packages/script_generation_agent/script_generation_agent/sequence.py`: `choose(level, ku) -> Sequence`,
  which holds each part's slots (speaker, step, what the line does, whether it shows a snapshot), the snapshot band
  per part, where the wrong idea and the predict line may sit, and the reason string for the record.
- `snapshot_beats.roles`, `snapshot_beats.BANDS` / `band_problems` and `storyboard.skeleton` all read from it, so
  the two beat plans stop being kept in step by hand.
- `slang.MOVES` tags move with the slots (hook / commit / followup / result); L1 loses "commit".
- Tests: rewrite `tests/test_snapshot_beats.py`, `tests/test_storyboard.py`, `tests/test_level_script.py` cases
  per level x kind x misconception; one table-driven test that lists every sequence, so a change to the table
  shows up in review.

### 3. Prompts and critics
- `prompts.py`: replace the per-level text, `DIALOGUE_SECOND_DELIVER` and `_DIALOGUE_FRAME` with text generated
  from the chosen sequence; drop the hook wording (the earlier review: seductive details hurt most in short,
  system-paced video).
- The planner's part tags: `wrong=True` only allowed where the sequence has a wrong idea.
- Critic rubrics (`dialogue_critique_system_prompt`, `storyboard_critique_system_prompt`): judge against the
  sequence. Remove "score <=5 if the misconception is never corrected" when the sequence has none; add "L1 every
  term glossed and every worked step labelled", "L2 the left-out step is really left for the viewer before it is
  shown", "L3 the comparison or assumption is real and the video resolves it".
- `misconception.py` (the clip after a confident wrong check answer) is unchanged: it is already a refutation.

### 4. Quick check by level
- `packages/assessment_agent/assessment_agent/video_app_data.py` `video_prompt` gets the level and asks for:
  L1 what the idea means; L2 which step or approach is right and why; L3 which approach works under a changed
  condition and why. Distractors come from `ku.misconception` when there is one.
- App unchanged: `QuickCheck.tsx` already pauses after the last Deliver segment and records the answer.

### 5. Check it
- Offline: all tests, plus a dry plan (no API) that prints the chosen sequence for every KU in the pilot decks.
- Live (needs API credit): a fixed set, e.g. 4 CS + 4 maths KUs (binary search, a QuickSort KU, a Ch9 probability
  KU, a calculus KU, ...) x 3 levels. Compare with the current main on critic scores per level, the visual
  benchmark, length, and cost. Copy `kus.json` before runs (as before).
- Expert check before any learner study: send one KU at all three levels to a maths and a CS professor with a
  short rubric (right amount of guidance, conceptual build-up, formal rigor, room to reason). This is the step your
  research note recommends, and it is the evidence the paper needs that the videos carry out the design.

### 6. Later, not on this branch
- A real in-video prediction tap in place of "pause and guess" (a recorded answer is stronger than a spoken
  prompt). App and data change; decide after step 5.

## Status (2026-12-03)

Done, offline only (no videos generated, no API calls; tests: 1010 passed):
- Steps 1-4: KU fields and extractor rules; `sequence.py` (the stage table above, `choose(level, ku)`), feeding
  the snapshot-led beats, the planned skeleton, the prompts, the dialogue checks and the critics; the quick check
  worded by level (`video_app_data.checkpoint_focus`). Each script records `sequence` = {name, reason}.
- Goal-first opening at every level. The hand-written examples follow it: L1 and L3 rewritten, the L2 example and
  the 11 module examples reordered by `storyboard_example.goal_first`; the whole-video picture program example
  (`scene/examples.py` GEOMETRIC) puts the wrong idea in Initiate.
- `tests/test_sequence.py`: every level x KU shape (kind, misconception unknown/none/present, alternative).

First live test (2026-12-03, runs/seq-prob, Bert's Probability Ch 9 notes, ku-clt-statement at L1-L3, ~$0.83):
the sequences show up as designed, but the videos ran 131-154 s (320-416 words) and L1's worked example was the
MGF proof. Fixed:
- Length: the writer now sees each line's word range beside the planner's point, and a script over 290 words
  (about 120 s at the measured 2.4 words/s, pictures included) is written once more with its longest lines named;
  the first draft is kept if that rewrite fails another check. (`storyboard_plan.LENGTH_CAP_WORDS`, `too_long`.)
- L1 concept Deliver 2: a worked example that uses the idea on numbers (the slides' own, or one small case with
  easy numbers), never a proof (`sequence.L1_NUMBER_EXAMPLE`; also in the planner, the critic and the monologue
  prompt).

Not done: the backfill script (needs API credit), the dry plan over the pilot decks (their KUs have no new fields
yet, so all get the defaults), the live comparison in step 5, and the expert check.

## Decisions (2026-12-03)

- **D1.** L1 has no confident wrong answer: the peer asks a naive "why can't we just...?" question that the
  explainer answers at once.
- **D2.** The research contribution is the SyllaByte system as a whole, tested for engagement and learning outcomes
  against business as usual, not any single feature. The sequences are design choices inside the system, justified
  by the literature. H2 names the system, not "misconception-confronting dialogue".
- **D3.** L3 keeps concise worked reasoning (a short 2-3 step argument). Note it as a deviation from proposal §3.3
  ("L3: no worked example").
- **D4.** Aim for about 120 s at every level, shorter or slightly longer when the content justifies it.
- **D5.** Two KU kinds (concept, procedure) to start; add more only if testing shows the two are not enough.

## What to claim

Describe it as prior-knowledge-adaptive sequencing informed by expertise reversal, pre-training, worked-example
fading, misconception refutation, comparison of methods and ICAP. Do not call the three sequences proven: the
techniques have support, but this combination in 1-2 minute AI-made dialogue videos has not been tested.
