# Dialogue tone: casual or academic

Pilot feedback (2026-12): some students wanted less Gen-Z slang. A student now picks how the videos' two characters
talk, on the profile screen, under "How should the characters speak?":

- **Casual & conversational**: friendly explanations, natural reactions, and occasional appropriate humor. This is
  the dialogue as it was (slang.json phrases in the lines the plan marks, 2 or more per video).
- **Academic & straightforward**: clear, professional dialogue with minimal slang or jokes.

## Decisions

- 2026-12-04 (user): chosen once, as a setting on the profile screen (not before each check); casual by default;
  changeable at any time; it applies to videos made from then on.
- 2026-12-04 (user): everything else is preserved. Same two characters, same tutoring frame (objective, questions,
  the peer's planned wrong idea and its kind correction, the predict line, the restatement), same pictures, same
  length, level and explanation emphasis. Only how the lines are said changes.
- 2026-12-04 (user): it can be switched off, like the emphasis picker and the lecture plan.

## How it works

- **Where it is kept.** `AppSettings.dialogue_tone` (`casual` | `academic`; missing = casual), in the student's
  profile, so one setting covers all their courses. A change is logged as a `tone_chosen` event
  (`{tone, from}`).
- **Which videos it reaches.** A KU's video is asked for in the student's tone when it is first needed
  (core `videoRequests(..., tone)`). Once a made video reaches the student it is pinned (`made_tone`, beside `made`
  and `made_emphasis`), so a video they have keeps its tone. A change asks for the videos not made yet in the new
  tone; requests already queued in the old tone are kept (a classmate may want them, the worker may have started),
  so a change mid-lecture can make a few extra videos.
- **Server.** `tone` joins the key of `video_requests` and `videos` (an old database is rebuilt with every row
  casual). Job ids: `ku|level`, `ku|level|formal` as before; `ku|level|<emphasis>|academic` for academic. Folders and
  media paths: `L2`, `L2-formal`, `L2-academic`, `L2-formal-academic` (`videoVariant`, `parseVariant`). The video
  job's payload carries `tone`. The researcher export `emphasis.csv` has a `tone` column (a video's tone; on a
  sitting row, the student's setting now).
- **Worker.** `run_video_job` reads `payload.tone` and passes it down (`generate_shorts.run_ku` ->
  `write_storyboard` -> `write_storyboard_planned` -> `sequence.choose(..., tone=)` -> `with_tone`).
- **The script.** The picture is planned exactly as for casual (the planner's prompt is identical, so the two
  videos show the same thing and the planning calls can be reused). From the line-writing step on, academic:
  - takes the casual-phrase slots out of the line plan (`storyboard.no_phrases`; word ranges kept, so the length
    stays);
  - gives the writer the "Academic voice" section in place of "Casual phrases": it names every listed phrase to
    avoid, and no jokes or exaggerated reactions (`prompts.voice_section`);
  - scores with a rubric that marks slang and jokes down instead of requiring 2-6 phrases (`prompts.shared_rubric`;
    the critic gets the same);
  - shows the writer its example without the casual phrases (`storyboard.plain_example`);
  - removes any listed phrase the writer still uses, where the line stands without it (`fix_slang(tone=)`,
    `storyboard._strip_plain`), and sends back the rest (`validate_dialogue(..., tone)`).

## The switch

`SYLLABYTE_DIALOGUE_TONE=off` (also `0`, `false`, `no`) in the server's environment, read at start, so restart the
server. It reaches the app as `CourseConfig.dialogue_tone = false`:

- the profile screen hides the setting;
- a new choice is refused ("switched off");
- a choice already made is kept, and the videos asked for later follow it (as the emphasis switch keeps earlier
  choices). To put everyone back on casual, a researcher would also have to clear the students' settings.

On by default. The app screen needs a new build (TestFlight); the server and worker work without it, and an app
without the screen simply never sends a tone (everyone casual).

## Study and proposal

- Another learner choice, logged per video (like the emphasis): a covariate in the analysis.
- The proposal describes the Gen-Z dialogue style: offering an academic tone is a small change from it, to note in
  the methods. Check with the IRB whether a new in-app setting needs an amendment (as for the emphasis picker).

## Not checked yet

- No live video has been made in the academic tone (about $0.17 a video). The code paths are tested with stubbed
  model calls: core 354, server 208, Python 1272, mobile 103 tests.
- The profile screen has not been seen on a phone.
