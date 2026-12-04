# Every checkpoint gets its answer and the reason

2026-12-04 (user): "ensure we explain what the answer is and why that is the case after every checkpoint."

## What was wrong

- The video pauses right after the peer's predict question (the in-video quiz, pilot-fix-2), and the explainer's next
  line answers it. Only the prompt asked for the reason, and nothing checked. In runs/quiz-peer (Ch9 CLT) the answer
  was "It tends to e to the t squared over two, the moment generating function of N zero one." The reason only came
  in the final check line.
- A question could be left hanging. In the academic weak-law test video (2026-12-04), "Pause: for coin flips, what is
  sigma squared?" was never answered, and the peer then said "Your turn: what does the bound become for coin flips?"
  to the viewer and moved on.
- The line layout itself could do this: when a picture had more steps, `sequence.part_lines` could give the build
  line right after the peer's question to the peer (Level 1 and the concept sequences, four steps or more), so the
  question was followed by its asker.

## What changed

- **The answer after the pause** (`sequence.answers`) asks for the answer outright, then why it holds ("..., because
  ...", "..., since ...", or "answer: how it follows"). `validate_dialogue` checks it (`script_writer.gives_reason`: a
  word that brings in a reason, such as because, since, given that, due to, comes from; or the answer, a colon, and
  how it follows) and sends a line without a reason back to the writer. "So", "therefore", "thus", "hence" and "which
  means" bring in what follows FROM the answer, so they don't count, and neither do "Exactly:" alone or a casual
  phrase. 11 of the 14 worked examples already did this; 3 that used "so" were reworded. The line keeps its word
  range, so videos don't get longer.
- **No question left hanging.** A line ending in a question mark must be followed by the other character (answering,
  or turning it back with a question of their own), and the video never ends on a question.
- **Only the predict line pauses the video.** No other line may tell the viewer to pause or that it is their turn.
- **The layout** starts the build lines after a question with the other character. A test walks every sequence
  (kind, level, misconception, emphasis, prerequisites) with 0-8 picture steps.
- **The writer's prompt and the critic's rubric** say the same: an answer with no reason is an issue, and no question
  is left unanswered.
- **The quiz card in the app** already shows "Right" or "Not quite", the right answer when the student missed it,
  and the explanation ("why the right option is right", item_writing). The checkpoint question's explanation is now
  asked to give the same reason the explainer gives.

## Live check (2026-12-04)

Two Ch9 videos at Level 2, casual: `runs/lecture-plan/prob-ch9/videos-L2-checkpoint` (main checkout), $0.45.

- CLT statement: the first draft's answer had no reason; the check sent it back, and it came back as "It tends to N
  zero, one, because the centered mean now has spread one and the CLT gives a bell." (a reason, if a thin one).
- Weak law: "Plot twist: it goes to zero. So the sample mean converges to mu in probability." passed the first
  version of the check: the casual phrase made it look like "answer: how it follows", and the "So" sentence is what
  follows from the answer, not why it holds. The check now takes casual phrases out first and does not count a
  sentence opening with "So"; that line would now be sent back.
- Remade weak law (`videos-L2-checkpoint2`, $0.25): "Plot twist: it goes to zero, so the sample mean converges to mu in
  probability." passed again, through "so". The check now counts only words that bring in a reason (because, since,
  ...), not ones that bring in a consequence (so, therefore, thus, hence, which means).
- Remade again (`videos-L2-checkpoint3`, $0.25): the check sent back the "so" answer, and the rewrite says "Plot
  twist: it goes to zero, because n sits in the denominator, so the sample mean converges to mu in probability." The
  reason is there. 116 s (the first weak-law video: 117 s); critic scores within a point of the earlier runs.
- Every question in both videos was answered by the other character; no line told the viewer to pause.
- The check finds a reason word, not a good reason: whether the reason is right and enough is the critic's job (its
  rubric now marks an answer with no reason down).
