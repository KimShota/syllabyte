# Pilot feedback fixes

Branch: `pilot-feedback` (from main dc56262d, 2026-12-02).

Source: "SyllaByte Pilot Study Findings and Fix List" (6 students: 3 CS, 3 math;
18 video ratings). Correctness scored 5.0/5 on every rating. The weakest scores
were "suits my level" (3.78) and "narration pace" (3.94), with 9 of 18 ratings at
3 or below on each. The work on this branch targets those two scores without
touching what worked: the UI, the two-character dialogue, the visuals, and the
short swipeable format.

## Decisions already made

- SyllaByte supports both first learning ("0 → 1") and review ("1 → 10").
  Beginners must be able to learn new material; students who know it can use it
  for review.
- Script flow goal → intuition → formal result → worked step → summary is not
  yet known to be pedagogically sound. Check the literature before building it.
- Pre-check: bullet points only where they help. Showing the graph or figure a
  question refers to is optional; skip it if it costs too much.
- Visual fixes (asymptotes, line weight, Bellman–Ford table without its graph)
  are subject-specific and optional.

## Fix first

- [ ] Open each video with context: one line on what it teaches and why, a short
      primer on prerequisite terms, and whether the example is the point or an
      illustration. (P3, P5)
- [ ] Explain jargon as it appears: the script generator lists every technical
      term it uses and checks it against what the slides define; undefined terms
      go into the primer. (P3, P5)
- [ ] Rebuild the script structure (see decision above). (P2, P3, P6)
- [ ] Render all math in LaTeX: pre-check, on-screen visuals, subtitles. (P2, P3, P6)
  - [x] App: questions, options and explanations render `$…$` / `$$…$$` with MathJax → SVG on the
        phone (pre-check, in-video checks, misconception checks, missed-question list). Old Unicode
        questions still show as before.
  - [x] Question writer writes maths in LaTeX; a code check sends back LaTeX the app would show raw.
  - [ ] Live check of the writer's LaTeX (blocked 2026-12-02: API credit balance too low).
  - [x] Video on-screen labels: dropped (decided 2026-12-02, not needed).
  - [x] Subtitles: captions show the spoken words, so they hold no formulas; nothing to render.
- [ ] Learner controls: rigor (intuitive ↔ formal), tone (casual ↔ technical),
      format (dialogue ↔ single-voice lecture); default inferred from the
      pre-check. (P1, P2, P4, P6)
- [x] Pre-check feedback: score by topic and an explanation per answer after
      submitting. (P3, P5)
  - The lecture check's result screen (app/quiz/checked.tsx) shows "N of M right", a bar per topic, then each
    question with the student's answer, the right one and the explanation. Core: `getSittingReview`
    (logic/sittingReview.ts); "Not sure yet" counts as not right.
  - Not for the baseline: its estimates are the study covariate and stay hidden (condition-b-plan B3). Safe for
    the post-test, which is a separate instructor-written bank (research-design §7.5).
- [ ] Lighter pre-check: shorter questions, conceptual checks, at most one
      calculation that needs no paper. (P5, P6)
- [ ] Show what processing is doing: progress bar with named stages, take the
      pre-check while videos generate. (P1, P4, P5, P6)
  - [x] Lecture page before its check is done: no roadmap of "Drafting from slides" topics. It
        shows the questions being written (real progress), then "Take the quick check to unlock your
        videos", the three steps, and the lecture's topic titles (titles only: summaries could give
        answers away).
  - [x] After the check: progress while the videos are made: dropped (decided 2026-12-02, not
        needed; the done screen keeps its timed bar).

## Next

- [ ] Weight topics by importance; keep videos on core concepts. (P2, P5)
- [ ] Harder in-video questions with a different example, shown at the moment the
      character asks; optional "work it out" question after the video. (P3, P4, P6)
- [ ] Visual fixes (optional, see above). (P3, P5)
- [x] Colour subtitles by speaker. (P3) Branch pilot-fixes-2, 916dfb9c: explainer white, peer
      pale lavender, colour-key words keep their diagram colour; `caption_colour` in cast.json.
- [ ] Merge repetitive videos on the same topic. (P3)
- [x] Player: double-tap skips 10 s, smoother scrubber, hint that the feed
      scrolls. (P5) Branch pilot-fixes-2: double tap left/right skips 10 s (more taps add up);
      the bar glides between time updates and the video follows the finger while dragging;
      a "Swipe up for the next video" card at the end of each video, and until the student
      has swiped once, the feed lifts to show the next page.
- [ ] Match feed scroll direction to the roadmap. (P5)

## Explore (not on this branch unless decided)

- Hands-on practice mode with pen-and-paper problems. (P3, P6)
- HTML-rendered interactive visuals. (P5)
- Per-student visual density (more equations vs. more diagrams). (P1)
- Open-ended pre-check questions. (P2)
