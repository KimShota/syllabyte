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
  ...", "..., so ...", or "answer: how it follows"). `validate_dialogue` checks it (`script_writer.gives_reason`: a
  reason word, or the answer, a colon, and how it follows; "Exactly:" alone and a line-opening "So" don't count) and
  sends a line without a reason back to the writer. The worked examples already did this. The line keeps its word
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

## Not checked yet

- No live video has been made with these rules (about $0.22 a video).
