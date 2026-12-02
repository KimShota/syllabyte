# What SyllaByte studies: research design draft

Draft, updated 2026-11-26. Built from:

- the capstone proposal (source of truth);
- the 15 papers in `Capstone/literature/`;
- a search of recent work (CHI, AIED, ACL, L@S-adjacent, C&E, BJET; 2023–2026);
- the IRB documents (`Capstone/irb/revised-2026-11-20/`) and the pilot plan ("SyllaByte Pilot Study Plan Students and
  Professors");
- the paper template "AIED 2027 Paper Template — following Ruffle&Riley".

Anything that changes the proposal's research design is marked **[sign-off]** and collected in §9.

**Target:** a full paper at **AIED 2027**, structured like Ruffle&Riley (Schmucker et al., AIED 2024).

- **Deadlines are unverified.** The template says abstracts are due Jan 22, 2027 and papers Feb 1, 2027. No AIED 2027
  call was online on 2026-11-26. AIED 2026 had abstracts due 26 Jan and papers due 2 Feb.
- **Check when the call is out:** the dates, the page limit (14 pages including references, per the template), the
  tracks and the anonymisation rules.

---

## 0. The whole plan in one paragraph

**What SyllaByte is, in one line:** short videos of *your* course, at *your* level, for every topic. It has two main
features, plus one teaching format:

- **Course grounding:** each video is generated from the course's own syllabus and slides, and re-teaches them rather
  than narrating them.
- **Per-topic level personalization:** a short adaptive pre-check before each lecture sets Level 1, 2 or 3 for each
  topic.
- **The teaching format:** a **vicarious tutorial-dialogue framework** (`research_notes/dialogue-framework.md`).
  - **This name is our own label for the combination, not an established framework.** The established terms are
    *vicarious learning* (Cox et al. 1999; Craig, Gholson et al. 2000s), *observing tutorial dialogues* (Chi et al.
    2008), *dialogue vs monologue videos* (Muller et al. 2008; Chi, Kang & Yaghmourian 2017, verify), the *five-step
    tutoring frame*, the *deep-level-reasoning-question effect* and *refutation texts*.
  - In the paper, describe it by its parts and their citations, and introduce any name as "our design".
  - CLT-bLM phases at the video level.
  - Inside each phase, Graesser, Person & Magliano's (1995) five-step tutoring frame (question → peer's answer →
    feedback with the reason → building the answer together → the peer restates it).
  - The peer asks deep-level reasoning questions (Craig et al. 2006).
  - The peer voices a misconception, refuted *with an explanation* (Kendeou et al. 2014).
  - One pause-and-predict line (Chi et al. 2008).
  - `validate_dialogue` and the critic enforce these rules.

The paper follows the mentor's six steps: design rationale → system → pilot → refinements → expert study → user study.

| Study | What it shows | Status |
|---|---|---|
| **Study 1, pilot** | The system works end to end on real courses; the issues found led to specific changes | Sessions done (Nov 2026); write-up pending |
| **Study 2, expert evaluation**, plus a technical comparison | Grounding, accuracy and multimedia quality vs Code2Video and TheoremExplainAgent; the three levels really differ | Dec 2026–early Jan 2027 |
| **Study 3, user study** | Within-subjects **2×2** (matched vs one-size level × tutorial-dialogue framework vs plain exposition) with a one-week delayed test. It tests both learner-facing features. | J-term 2027 |

The semester-long in-course A/B study in the IRB becomes optional and exploratory (§8).

---

## 1. Limitations in prior work → SyllaByte feature → what should improve

"Tested in" says which study produces the evidence:

- **P** = pilot (Study 1)
- **E** = expert study (Study 2)
- **T** = technical comparison (part of Study 2)
- **U** = user study (Study 3)
- **B** = automatic benchmark already in the repo
- **F** = field deployment (optional)

### 1A. What the videos are made from

| Limitation in prior work | Evidence | SyllaByte feature | What should improve | Tested in |
|---|---|---|---|---|
| Generators start from a topic or problem statement, not a course's own material. | LASEV, Code2Video, TheoremExplainAgent (ACL 2025) and PIVOT start from a problem, theorem or topic. ReelEd clips YouTube. Adaptive Syllabus makes syllabi, not videos. The AI Video Methodology paper writes scripts by hand. | Students upload their own course's syllabus and slides. The system extracts knowledge units (KUs) from the decks, writes each script from the slides, and shows slide snapshots inside the video. | The videos match the course's notation, scope and examples. Experts rate "consistent with how this course presents it" higher than for a topic-only generator, and they flag fewer off-syllabus claims. | E; T (topic-only ablation) |
| Slide-to-video systems narrate the slides rather than re-teach them. | AutoLectures (arXiv 2505.02966) narrates slides with highlights. Bespoke (arXiv 2609.26540) rewrites a lecture for an audience but was judged only on "MOOC quality". Reviewers will also know NotebookLM, a commercial tool that makes two-host audio and narrated videos from uploaded documents. | Re-teaching: CLT-bLM phases, a worked example from the slides, and new visuals computed from the content (e.g. real algorithm traces). | Higher pedagogy and Mayer-principle ratings than narrated slides. | E (optional third baseline) |

### 1B. Who the videos are for (personalization)

| Limitation in prior work | Evidence | SyllaByte feature | What should improve | Tested in |
|---|---|---|---|---|
| Personalization is by interest or self-chosen difficulty, not by measured prior knowledge. | Generative Lecture: analogies from interest keywords and a self-set difficulty slider; low-knowledge learners stayed at the lowest setting. Sci. Reports 2026: interest-personalized AI videos were *preferred*, but learning was not measured. PAGE (arXiv 2509.15068) adapts to background and interests. **Exception, the closest prior work:** Adaptive Microlearning (Hettiarachchi et al., ICAC 2025) *does* use a 2PL IRT CAT diagnostic to set beginner/intermediate/advanced scripts (Bloom level by level, CLT-bLM phases, Manim + TTS, a post-video quiz). Its diagnostic appears to give one ability estimate rather than one per topic (check before claiming this in the paper), and its source is YouTube transcripts, not the course's own slides. | A per-KU adaptive pre-check before each lecture (3 tiers, "Not sure" counts as wrong) sets Level 1/2/3. Each level changes the script's Bloom level, vocabulary, analogy use and worked-example depth (`LEVEL_BRIEF`). | The expertise reversal effect predicts that matched videos beat a one-size video: novices gain from more guidance, and experienced learners lose less time on what they already know. Expect higher post-test and delayed scores, and higher "right level for me" ratings. | U (factor A), E (are the levels really different?) |
| No long-term learner model; one assessment at the start, then personalization drifts. | PIVOT's own limitation ("does not model long-term knowledge tracing … individualized difficulty estimation"). GenAI Pedagogical Framework (Timande) names personalization drift. Proposal §1. | Levels are re-estimated at every lecture's pre-check, not once at the start. | Levels track the student over the semester. Only a multi-week deployment can show this. | F (exploratory) |
| No study tests whether *generated* video adapted to *measured* prior knowledge helps. | The 2025 expertise-reversal meta-analysis (Tetzlaff et al., *Learning and Instruction*) shows the effect for human-designed materials: d ≈ 0.51 for low-knowledge learners with high guidance, d ≈ −0.43 for high-knowledge learners. My searches found no test with LLM-generated video. Adaptive Microlearning comes closest: it adapts by measured level, but its learner study (n = 60) compares 2–6 min shorts with ~30 min full-length videos. That comparison confounds length and format, it never isolates level matching, and it reports no inferential statistics. Its only evidence on levels is expert "cognitive appropriateness" means (3.8–4.0 from 7 experts). This is a search result, not proof that none exists; recheck AIED 2026 and L@S 2026 proceedings before writing "first". | Claim C2 (§2). | — | U |

### 1C. How the videos teach

| Limitation in prior work | Evidence | SyllaByte feature | What should improve | Tested in |
|---|---|---|---|---|
| Generated videos have weak or implicit pedagogical structure. | PIVOT §1: "lack explicit pedagogical guidance, such as clear learning objectives, prerequisite activation". Code2Video optimises aesthetics and quiz transfer. | CLT-bLM phases (Prepare → Initiate → Deliver → End), a stated objective, prerequisite activation, and a recap. CLT-bLM is borrowed from Adaptive Microlearning, so it is not a contribution. | Experts rate logical flow, pre-training and segmenting higher than for the baseline. | E |
| Videos are passive and don't address misconceptions. | PIVOT adds remediation videos but was evaluated by experts only. Classic work: watching a tutor–tutee dialogue that voices and resolves a misconception helped physics learning (Muller et al. 2008; Chi et al. 2008). **VIVID** (Choi et al., arXiv 2403.09168, probably CHI 2024; confirm) uses an LLM to turn lecture scripts into vicarious tutor–tutee dialogues. Those are *text* dialogues that instructors edit, evaluated with 12 teachers and no learners. | The vicarious tutorial-dialogue framework, machine-checked by `validate_dialogue`: the five-step tutoring frame inside each CLT-bLM phase (Graesser et al. 1995), deep-level reasoning questions (Craig et al. 2006), misconception refutation with explanation (Kendeou et al. 2014) and a pause-and-predict line (Chi et al. 2008). An in-video check question with confidence. | Learners learn more from the framework than from plain exposition of the same KU at the same level. Experts rate misconception handling and generative activity higher. | U (factor B); E |
| Engaging extras can hurt learning (seductive details). | Meta-analysis: seductive details lower learning, g = −0.33 (Sundararajan & Adesope 2020). The harm is worse when the extra is constant or sits next to the relevant diagram. LLM+TTS dialogue lessons show trade-offs: dialogue beat single-speaker TTS on comprehension, but evidence is early (arXiv 2607.12235, 2608.20822). "Peter and Stewie explain X" is also a well-known AI-generated TikTok genre, so reviewers will read the current cast as that genre. | Gen-Z slang only from a lexicon, at most one phrase per 2–3 lines, never in a definition, formula or recap. Characters are confined to the bottom band. **Original characters replace Peter/Stewie before any study footage.** | Experts' **coherence** rating should not be lower than the baseline's. If it is, the slang or characters are a cost, not a feature. | E (coherence item); U |

### 1D. How the videos look

| Limitation in prior work | Evidence | SyllaByte feature | What should improve | Tested in |
|---|---|---|---|---|
| LLM-written Manim code fails to render or hallucinates APIs. | 38% render failure (LLM+Manim, INISTA 2025). Code hallucinations and LaTeX errors (TheoremExplainAgent). | Scene grammar: picture programs run in a sandbox (default), with the older tested templates as a fallback (`SYLLABYTE_PICTURES=templates`). | Render success ≥ 75% (proposal target), coverage of KUs, and higher render success than the baselines. | B; T |
| Layout and visual–narration mismatch. Humans catch these; automated judges miss them. | Code2Video: humans are "highly sensitive to even brief occlusions" that VLM judges miss. EduIllustrate: expert agreement on layout is only α ≈ 0.30. SciTalk: refinement loops add visual clutter. | Scene grammar and snapshot-led beats, so what is drawn is what is said (the VA score went from 4.6 to 6.0). Colour-keyed terms, and captions timed to word timings. | Experts rate **temporal contiguity**, **spatial contiguity** and **signalling** higher than the baseline, and flag fewer layout defects. | E; T (ablation); B |

### 1E. Accuracy, trust and cost

| Limitation in prior work | Evidence | SyllaByte feature | What should improve | Tested in |
|---|---|---|---|---|
| Errors in AI content, which learners rarely detect, especially when the delivery is polished. | Generative Lecture §7.4 (even small mistakes broke trust). ReelEd: summaries "oversimplify, miss key context, or include errors". Students often miss errors in LLM output and find hallucinations "convincing" (ASEE 2025; arXiv 2602.17671). | Slide grounding; maths and arithmetic checks; questions reviewed against the slides; "Report a problem"; research-team spot checks (promised in the IRB). | Errors per video and the publishable rate (LASEV rubric ≥ 2 on ≥ 85% of videos, the proposal's target). **Only experts can judge this**, because learners cannot be relied on to spot errors. | E |
| Instructors want control, but most systems give them none. | Generative Lecture's instructors asked for curation and approval. PedaCo-Gen (CHI EA 2026) puts educators in the authoring loop. Stan targets instructors. | **Not addressed.** Students upload; there is no instructor review step. | — the expert interview asks what instructors would need (RQ6). Treat this as a limitation in the write-up. | E (interview) |
| Course-scale generation is costly or unreported. | Most generators report neither cost nor time per video, or report much more than SyllaByte. | ≈ $0.17 and ≈ 1 min per video; critic skipped in app jobs. | Cost and time per video next to the baselines, plus a whole course × 3 levels priced and timed. | T |

### 1F. How prior work was evaluated (this shapes the studies, not the system)

| Weakness in prior evaluations | Where | What our studies do instead |
|---|---|---|
| Single session, immediate test only. | Generative Lecture, ReelEd, Code2Video, Ruffle&Riley (AIED 2024), Leiker et al. (AIED 2023), Netland et al. (C&E 2025) | One-week delayed test (U). |
| Confounded comparisons. | ReelEd: short vs long **and** AI vs not. Adaptive Microlearning: shorts vs 30-min videos. Ruffle&Riley: 4 min reading vs 18 min system (time on task differs). The proposal's A/B: videos **plus** usual study vs usual study. | Factorial ablation: same pipeline, topics, visuals and time window; only the level or the narration format changes (U). |
| Expert ratings without blinding or rater agreement; mixed rater pools. | PIVOT (32 teachers, high-school and university mixed, no agreement reported). Bespoke (each video seen once, no agreement). Adaptive Microlearning (7 experts, means only). | Unlabeled videos, random order, Krippendorff's α per item, raters screened by criteria (E). |
| Automated or simulated evaluation stands in for people. | GenAI Framework (simulation); AI-Driven Microlearning (OULAD prediction); Code2Video TeachQuiz (VLM proxy); PIVOT (VLM/LLM judges); SciTalk (model feedback diverged from humans). | Real instructors and real students. Automatic scores are reported only alongside expert scores (T next to E). Optionally, measure how well our automatic critic agrees with experts (RQ8). |
| Preference reported as if it were learning. | Sci. Reports 2026 (preference only). Generative Lecture (lower frustration, no learning difference). | Learning is the primary outcome; preference and experience are secondary (U). |
| AI video ≈ human video on learning; human video wins on enjoyment. | Leiker 2023 (n = 83, p = .80); Netland 2025 (447 participants: same learning, small enjoyment advantage for human videos); Xu 2025 BJET; the Systematic Review (lower social presence). | We don't re-test "AI vs human video"; it is already answered. Our contributions are course grounding, level matching and the dialogue format. |

---

## 2. Positioning: main features, what's novel, what's claimed

### 2.1 Features, by role in the paper

| Feature | Role | Novel? | Evidence comes from |
|---|---|---|---|
| **Course grounding**: whole course from syllabus + slides, re-taught rather than narrated | **Main feature**; the proposal's title ("…from Course Syllabi and Lectures") | Yes against research generators (topic-only). Partly against slide-to-video tools and NotebookLM. | E (fidelity, accuracy vs topic-only baselines); T (topic-only ablation) |
| **Per-topic level personalization**, re-checked every lecture | **Main feature**; the proposal's central idea ("calibrated to each student's assessed prior knowledge") | The feature isn't (Adaptive Microlearning). **Testing whether it helps is.** | U (factor A); E (blind level sort) |
| **Vicarious tutorial-dialogue framework** (five-step frame + deep questions + refutation with explanation + predict, in CLT-bLM phases; enforced by `validate_dialogue`) | Teaching format (DG4); **not in the proposal** (added 2026-11-04) **[sign-off]** | Partly (VIVID: LLM-written text dialogues, instructor-edited). Not found as automatically generated, rule-checked video tested with learners. The claim is the **framework**, not the two characters: Craig et al. (2006) found deep questions drive the vicarious-learning gain more than the two-voice format. | U (factor B); E (coherence) |
| Cost, speed, render reliability | What makes course scale possible | Supporting | T |
| Scrolling feed, vertical layout | Interface | No (ReelEd, Curious Shorts, short-form apps) | Described in §3 of the paper only |

### 2.2 What not to claim

- "First to personalize generated video by measured prior knowledge" (Adaptive Microlearning).
- CLT-bLM structuring (Adaptive Microlearning), and the IRT pre-check idea as such.
- Any of the instructional frameworks themselves (CLT-bLM, the five-step frame, deep questions, refutation with
  explanation). The contribution is **operationalizing them together** in generated video: the macro/micro
  integration, the mapping to beats, the adaptation to a watched dialogue, the machine-checkable rules
  (`validate_dialogue`), and generation per level. Ruffle&Riley does the same with EMT.
- "AI video works as well as human video" (already answered).
- The scrolling feed or the vertical layout.
- "Grounded in the professor's own materials": students upload them and no professor reviews them, so say "the course's
  own materials".

**Cite and position against:**

- Adaptive Microlearning (what you took: CLT-bLM, the IRT pre-check, Bloom level by learner level);
- VIVID (vicarious dialogue);
- Code2Video, TheoremExplainAgent and PIVOT (generators);
- AutoLectures (slide narration).

Check the proposal's reference [5]. It is used for both "AI-Driven Personalized Microlearning Framework" (Wiley CAE
2025) and "Adaptive Microlearning" (Hettiarachchi, ICAC 2025). Those are two papers, and the IRT and CLT-bLM claims
belong to the ICAC one.

### 2.3 Core claims

> **C1 (expert-verified precondition).** Videos generated from a course's own slides are accurate, faithful to the
> course and pedagogically sound, compared with state-of-the-art topic-only generators. Their three levels differ as
> intended.
>
> **C2 (learners).** Pitching each video at the student's measured level on that topic improves learning and one-week
> retention over a one-size version of the same video.
>
> **C3 (learners).** Teaching a KU through the vicarious tutorial-dialogue framework improves learning over plain
> exposition of the same KU, at the same level, from the same slides.

If C1 fails (the videos are wrong, or the levels don't separate), C2 can't be tested. That's why the expert study
comes before the user study.

**Fallback if the advisor does not sign off on dialogue as a contribution:**

- Drop C3.
- Dialogue stays as the fixed format in every condition.
- The user study becomes matched / one-size / slides-only (§7.9).

---

## 3. Research questions, sorted by who can answer them

| # | Research question | Who answers | Study | Main measure |
|---|---|---|---|---|
| RQ0 | Does the system work end to end on real courses, and what breaks? | Pilot participants, researcher | 1 | KUs extracted and correct, videos rendered, generation time, observed issues |
| **RQ1** | How accurate and faithful to the course's slides are SyllaByte's videos, compared with Code2Video and TheoremExplainAgent? | **Experts** (+ automatic) | 2 | Errors per video (with severity); LASEV publishable rate; course-fidelity item; PIVOT's automatic scores |
| **RQ2** | How well do the videos follow multimedia principles and sound pedagogy, compared with those baselines, and which parts of the pipeline account for it? | **Experts** (+ ablation) | 2 | Mayer-principle rubric; PIVOT's 7 items; ablation table |
| **RQ3** | Do Levels 1/2/3 differ the way they are meant to? *Manipulation check for RQ4.* | **Experts** | 2 | Level placement accuracy; Fleiss' κ |
| **RQ4 (core)** | Do students learn and retain more from level-matched than from one-size videos, and does this differ for novices and experienced students? | **Learners** | 3 | Post-test and 1-week delayed test |
| **RQ5 (core)** | Do students learn and retain more from videos built on the vicarious tutorial-dialogue framework than from plain exposition of the same KU? | **Learners** | 3 | Same tests |
| RQ6 | What would instructors need before letting students use SyllaByte? | Experts | 2 | Adoption interview (themes) |
| RQ7 | How do the two features affect perceived level fit, mental effort and engagement? | Learners | 3 | "Right level for me", Paas mental effort, replay/seek logs |
| RQ8 (optional) | Does SyllaByte's automatic critic agree with experts? | Experts (ground truth) | 2 | Spearman ρ per dimension |
| RQ9 (optional, field) | Over a semester, how are the videos used, and do levels track students (drift)? | Learners in their courses | F | Logs, level changes, trust over time |

**Why the split:**

- Learners can't judge accuracy or pedagogy: they don't know the answer, and polish hides errors. RQ1–3 and RQ6 go to
  experts.
- Experts can't show learning, because they already know the material. RQ4, RQ5 and RQ7 go to learners.

---

## 4. Paper structure (template mapping)

| § | Section | Pages | This plan |
|---|---|---|---|
| 1 | Introduction (3 contributions, Fig. 1 UI) | 1 | §2 |
| 2 | Related Work: 2.1 automatic educational video generation; 2.2 adapting instruction to prior knowledge | 1 | §1, §2.2 |
| 3 | Design Rationale and System (DG1–DG5, Fig. 2 architecture, Fig. 3 one KU at L1/L2/L3 with its `LEVEL_BRIEF`) | 2 | §4.1 |
| 4 | Methods shared across studies (IRB statement with protocol number) | 1 | §5–7 |
| 5 | Study 1: Pilot and Refinements (Table 1 = observation → change → DG) | 1.5 | §5 |
| 6 | Study 2: Expert Evaluation (+ §6.x technical comparison table) | 1.5 | §6 |
| 7 | Study 3: User Study (Tables 3–4, Fig. 4 replay/seek and confidence patterns) | 2.5 | §7 |
| 8–9 | Discussion, Limitations, Conclusion | 1.5 | — |
| | References | 1.5 | — |

### 4.1 Design goals (paper §3.1)

Sections 5–7 of the paper must refer back to these labels.

| DG | Design goal | Theory / prior-work gap |
|---|---|---|
| DG1 | Teach from the course's own materials, and re-teach rather than narrate | Fidelity; generators start from a topic (1A) |
| DG2 | Adapt to measured prior knowledge, per topic, re-checked every lecture | Expertise reversal; adaptation untested or self-set (1B) |
| DG3 | Structure every video pedagogically | CLT-bLM, Mayer's principles (1C) |
| DG4 | Teach through a vicarious tutorial dialogue: five-step frame, deep questions, misconception refutation with explanation, a predict prompt. Keep seductive details off the content. | Graesser et al. 1995; Craig et al. 2006; Chi et al. 2008; Kendeou et al. 2014; Muller et al. 2008; VIVID; Sundararajan & Adesope 2020 (1C) |
| DG5 | Keep visuals reliable and tied to the narration, at course-scale cost | 38% render failure; VLM judges miss layout defects (1D, 1E) |

---

## 5. Study 1: Pilot and refinements (steps 3–4)

**Status:** four pilot sessions ran in Nov 2026, one each in Calculus, Real Analysis (Ch. 3) and CS Stacks, plus the
earliest rehearsal. Participant data dirs under `apps/server/data/` are **not to be touched**.

**Before writing it up:**

1. **IRB coverage.** Confirm the pilot sessions were run under an approved protocol with consent.
   - If they were, the paper can report data and quotes.
   - If not, §5 can describe them only as internal testing (no participant data or quotes), and §4's "all studies
     were approved" sentence must be adjusted.
2. **Issue → change log, written now.** For each change record the date, the pilot (P1–P4, no names), the observation,
   the change, the commit and the DG it serves. Known so far:
   - Real Analysis pilot: KU maths check, Cantor rows, spikes, docx tables (branch `handwritten-notes`, f0bf6ff8,
     **not merged**).
   - Calculus pilot: label-power fix (**uncommitted**).
   - CS Stacks pilot: 11/11 KUs correct.
3. **Freeze the system.**
   - Merge `handwritten-notes`, commit the label-power fix, and add the dialogue/narrator switch (§7.3).
   - Tag one version, e.g. `aied-study-v1`.
   - Generate every Study 2 and Study 3 video from that tag.
   - Fixes found in Study 2 are applied to the specific videos only, and reported.

**Write-up shape:** guiding questions rather than hypotheses (template §5.1 allows this); the pipeline numbers per
pilot; then **Insights and Refinements** in full, as a numbered list tied to evidence and DGs. Table 1 is the
observation → change → DG table.

---

## 6. Study 2: Expert evaluation (step 5), with a technical comparison

### 6.1 Technical comparison (paper §6.x, one compact table; cut first if pages run out)

This follows PIVOT's structure, so the numbers can sit next to PIVOT's Tables 2–3.

- **Topics:** 20–40 KUs from real slides in two subjects (Data Structures + Calculus). Include the 8 user-study KUs.
- **Systems:**
  - SyllaByte at Level 2;
  - Code2Video and TheoremExplainAgent (both open source), given each KU's title and learning objective;
  - PIVOT, if its code is released;
  - optionally, narrated slides (AutoLectures-style).
- **Ablations:**
  - **topic-only SyllaByte** (no slides). This separates "better pipeline" from "slide grounding";
  - `SYLLABYTE_PICTURES=templates` (no scene grammar);
  - `SYLLABYTE_BEATS=planned` (no snapshot-led beats).
- **Measures:**
  - PIVOT's VLM Layout/Richness and LLM narration Accuracy/Logical Flow, using their Appendix B.2 prompts;
  - render success;
  - cost and time per video;
  - video length;
  - a course-fidelity score (terms, notation and scope against the slides);
  - **framework fidelity** (supports the operationalization claim):
    - the `validate_dialogue` first-pass pass rate and rewrites needed;
    - two coders annotating ~30 generated scripts for each move (deep question, misconception → refutation *with*
      explanation in the next line, predict line, peer restatement), with κ per move.
- **Cost:** paid API spend for the baselines and ablations. **Estimate it and get the user's OK before running.**

### 6.2 What experts compare (unlabeled)

The course and topics are **the same course and KUs the user study will use**, so the expert study also vets the
exact videos learners will see.

| Part | Videos per expert | Comparison | Answers |
|---|---|---|---|
| **A. Quality vs baseline** | 3 topics × 2 = 6 | SyllaByte (Level 2) vs the **strongest baseline from §6.1** (as PIVOT did), labelled "Video A/B", order randomized | RQ1, RQ2 |
| **B. Level placement** | 2 topics × 3 = 6 | SyllaByte L1/L2/L3, shuffled | RQ3 |
| C. Format (optional) | 1 topic × 2 = 2 | Tutorial-dialogue (B1) vs plain-exposition (B0) version of the same KU | Coherence check for C3 |
| D. Think-aloud (optional) | first pair in Part A | Comments while watching | RQ1, RQ2 (why) |
| E. Interview | — | Adoption, accuracy, what to change | RQ6 |

**Baselines.** Code2Video is the expected strongest baseline:

- It is open source and uses the same medium (Manim).
- Its videos are about the same length as ours (≈ 2 min vs our ≈ 1.5–2 min).

TheoremExplainAgent videos run over 5 minutes. If it turns out strongest, report length, and ask raters to judge "for
its length".

**Blinding:**

- Original characters replace Peter/Stewie.
- Keep labels neutral and randomize the order.
- At the end, ask each expert which video came from which system, and report how often they were right.

### 6.3 The experts

- **Number:** 5–6 for the main subject; at least 4 are needed to estimate rater agreement usefully. If math stays in
  the system's claims, add 3 math instructors for a small parallel set.
- **Who counts as an expert (all must hold):**
  1. Has taught, co-taught or TA'd the subject at university level for at least one semester.
  2. Holds or is studying for a graduate degree in the field.
  3. Is not involved in building SyllaByte and not a co-author.
- Record years of teaching and AI-tool experience to describe the panel.
- **Recruit from:** NYUAD CS faculty, lecturers and PhD/MS TAs; the pilot professors may know others. Remote
  participation is fine (online form + video call).
- **Compensation:** the proposal budgets $50 for 3 reviewers. Six reviewers at $20 is $120 **[sign-off: budget]**.

### 6.4 Procedure (≈ 75 min, one session, recorded with consent)

1. **5 min** – Consent; background.
2. **10 min** – Read the course slides for the topics (sent ahead).
3. **35 min** – Part A, with think-aloud on the first pair. Rating form after each video.
4. **15 min** – Part B (and C if used): rate each video, then place each topic's three videos as beginner /
   intermediate / advanced.
5. **10 min** – Blinding check and adoption interview.

Order is counterbalanced across experts: a Latin square over topics, with A/B order randomized within each pair.

### 6.5 Measures: the rating form (after each video)

1–5 scale (Strongly disagree → Strongly agree) unless noted. Keep it to about 15 items. Align wording with
PedaCo-Gen's items where they overlap (get the appendix). PIVOT's 7 items are included so means can be compared.

| Group | Item (short form) | Principle / source |
|---|---|---|
| Accuracy | Everything stated or shown is correct. **List each error with timestamp and severity** (critical / minor / cosmetic). | New; severity scheme from the pilot plan |
| Accuracy | Overall: 0 incorrect/unusable · 1 usable with noticeable flaws · 2 correct, minor issues · 3 publishable as is | LASEV 4-level rubric (proposal) |
| Fidelity | Consistent with how this course's slides present it (terms, notation, scope). | New (DG1) |
| Mayer | Nothing distracts from the idea (jokes, slang, characters, decoration). | Coherence (DG4 check) |
| Mayer | Key terms and steps are highlighted so I know where to look. | Signalling |
| Mayer | What is drawn appears when it is narrated. | Temporal contiguity |
| Mayer | Labels and text sit next to what they describe. | Spatial contiguity |
| Mayer | On-screen text doesn't duplicate the narration in a distracting way. | Redundancy |
| Mayer | Steps come in digestible pieces at a pace a learner can follow. | Segmenting; PIVOT "narration pace" |
| Mayer | Terms and prerequisites are introduced before they are needed. | Pre-training |
| Mayer | The narration is conversational and the voice is clear. | Personalization principle, Voice |
| Mayer | The viewer is prompted to think (predict, answer, explain). | Generative activity |
| PIVOT | Clear and easy to understand · engaging · clear logical flow · improves learning efficiency · improves teaching effectiveness | PIVOT Table 5 |
| Pedagogy | A common misconception about this topic is raised and corrected correctly. | PIVOT "error explanation"; Muller 2008 |
| Level (Part B) | This video suits: a beginner / an intermediate / an advanced student | New |
| Free text | "Anything incorrect or misleading? Timestamp." and "What would you change?" | Pilot plan |

### 6.6 Analysis plan

- **Rater agreement:**
  - Krippendorff's α (ordinal) per rating item, with bootstrap 95% CIs. Expect low α on layout items (EduIllustrate:
    ≈ 0.30).
  - ICC(2,k) for the averaged LASEV score.
  - Fleiss' κ for the level sort.
  - **Errors:** merge all flagged errors, then the researcher and one expert accept or reject each. Report errors per
    video and the share of videos with ≥ 1 critical error.
- **Ratings by dimension:**
  - Medians and IQRs per system.
  - Cumulative-link mixed model `rating ~ system + (1|expert) + (1|topic)`. As a fallback, Wilcoxon signed-rank
    tests, Holm-corrected, with effect size r.
  - The LASEV publishable rate (score ≥ 2) against the ≥ 85% target.
  - PIVOT items next to PIVOT's published means, with the caveat that raters and systems differ.
- **Level placement:**
  - % placed at the intended level (chance = 33%).
  - % of topics with all three placed correctly (chance = 17%).
  - Spearman ρ between intended and perceived level; Kendall's W for agreement between experts.
- **Themes:** an issue list coded by severity (blocks use / hurts learning / annoys / cosmetic), plus reflexive
  thematic analysis of the adoption answers. Quote experts as E1–En.
- **Optional RQ8:** Spearman ρ between expert means and SyllaByte's critic score.

### 6.7 Close the loop: rules set *before* the study (paper §6.5 "Implications for the User Study")

| Finding | Change before the user study |
|---|---|
| A critical error confirmed in any user-study video | Fix or regenerate that video; one expert re-checks it. If the fault is systematic, fix the pipeline and re-tag. |
| Levels placed correctly < 2/3 of the time, or two levels indistinguishable | Revise `LEVEL_BRIEF`, regenerate, re-check with 2 experts. **Don't run the user study until the levels separate.** |
| Coherence median < baseline, or experts name slang/characters as distracting | Reduce or remove slang for the study. Record the change. |
| Any Mayer item median ≤ 2 | A targeted pipeline fix (e.g. caption redundancy → keyword captions). |
| LASEV publishable rate < 85% | Report it honestly. Fix the user-study videos one by one until each is ≥ 2. |

Write down every change and its date. The paper reports "expert study → changes → user study".

---

## 7. Study 3: User study (step 6)

### 7.1 Design: within-subjects 2×2 factorial

Each student learns **8 topics**, 2 in each cell:

| | **Tutorial-dialogue framework (B1)** | **Plain exposition (B0)** |
|---|---|---|
| **Matched level (A1)** | Full SyllaByte | No framework |
| **One-size, Level 2 (A0)** | No personalization | Neither |

**What factor B manipulates: the whole framework, not just the number of voices.**

- B1 is the app's dialogue style.
- B0 is the existing monologue style (`--style monologue`): one narrator, the same CLT-bLM phases, KU, level and
  slides. It has no tutoring frame, deep questions, misconception refutation or predict line.
- Why not "dialogue vs one narrator reading the same lines"? Craig et al. (2006) found deep questions drive the
  vicarious-learning gain and still work inside a monologue. So that version would likely show no difference, and
  would test the part of the design that matters least.
- Muller et al. (2008) found refutation/dialogue videos roughly doubled gains over plain exposition (d ≈ 0.8), which
  supports testing the package.
- The cost: factor B can't say *which* ingredient helps. State this as a limitation; a dismantling study is future
  work.

**Why a factorial rather than removing one feature at a time:**

- **Power:** each main effect compares 4 topics with 4 per student, using all the data. One-at-a-time removal
  compares 2 with 2.
- **Interactions:** a factorial can test them, e.g. whether dialogue helps novices more, as vicarious-learning theory
  suggests.
- **A built-in reference:** the "neither" cell is roughly what a non-adaptive single-narrator generator gives.

This is also the shape of Ruffle&Riley's conditions, most of which remove one part of the system.

**Only features with a theory behind them are manipulated:**

- Level matching (expertise reversal) and dialogue (vicarious learning, misconception refutation) are manipulated.
- Grounding, scene grammar, snapshot-led beats and the feed are not. Learners can't reliably notice them; they are
  tested in Study 2 and the technical comparison.

### 7.2 Topics and counterbalancing

- **Course: Data Structures (CS)** **[decision]**. Templates exist (ArrayBars, DSA plugin), the Stacks pilot got 11/11
  KUs correct, and NYUAD has a natural novice/experienced split. Use an NYUAD instructor's slides with written
  permission. Calculus is the alternative.
- **8 KUs** from different lectures, with no prerequisite links between them, to limit carryover.
- **Counterbalancing:**
  - Latin square over topic → cell assignment (4 rotations) and over cell order.
  - N is a multiple of 8, so each rotation has equal novices and experienced students.
- Students aren't told which videos are personalized or why the format varies.

### 7.3 Materials

- **Videos are fixed in advance**, generated from `aied-study-v1` and checked in Study 2. That is 8 KUs × 3 levels ×
  2 formats = **48 videos**.
- **The plain-exposition (B0) version** is the existing monologue style. It needs less pipeline work than a new
  narrator transform, but three things must be matched or reported:
  - **Layout:** B0 must use the same 70/30 frame (Manim area the same size, a single narrator in the band, the same
    captions), not the full frame. Otherwise picture size is a confound.
  - **Length:** monologue scripts are 150–220 words and dialogue scripts 150–250. Check actual durations; keep the
    same fixed time window and report each video's length.
  - **Content:** same KU, level brief, worked example and slide snapshots. Only the framework moves are absent.
  - **Paid generation: estimate the cost and get the user's OK before running.**
- **Kept the same across all cells:**
  - The in-video check question is removed and replaced by the same post-video check question with confidence.
  - Misconception clips are off.
  - Each topic gets a fixed ≈ 4-minute window, with replays allowed and logged.
- **Original characters** replace Peter/Stewie.

### 7.4 The level-2 problem

For a student whose level on a topic is 2, A1 and A0 are the same video. To handle it:

1. **Recruit for spread:** half novices (did intro programming, not Data Structures), half experienced (completed it).
   Exclude students currently enrolled.
2. **Pre-register:** the primary test of factor A uses trials where the matched level ≠ 2. A sensitivity analysis
   includes all trials.
3. **Optional:** after the pre-check, the app assigns topics to cells with constrained randomization, putting topics
   whose level ≠ 2 into the A cells where possible. This trades some counterbalancing purity for power; decide
   before pre-registration.

### 7.5 Procedure

**Session 1 (≈ 90 min, supervised groups of 6–8 on phones with headphones, one 5-min break):**

| Min | Step |
|---|---|
| 5 | Consent, screening, demographics (IRB §5), prior courses |
| 10 | Adaptive pre-check on the 8 topics (fixed, expert/TA-reviewed bank). It sets levels and gives the covariate θ. |
| 32 | 8 learning blocks: video → check question + confidence → Paas mental effort (9-point) → "This was at the right level for what I already knew" (1–7) |
| 5 | Break / distractor |
| 25 | Immediate post-test |
| 10 | Experience: preference with reasons, trust items 13–16 (IRB §7.4), a dialogue-format item, a 5-min interview with a few students |

**Post-test:**

- 3 multiple-choice items per topic (one per tier, each with "I don't know"), so 24 items.
- 4 short-answer transfer items, one per cell, with topics rotated. Two raters score them blind to condition; report κ.
- **The items are separate from the pre-check bank, written or approved by an instructor, and piloted for floor and
  ceiling.** Hard tier-3 items prevent a ceiling for experienced students.

**Session 2 (online, 7 days later, ≈ 15 min):** the same post-test, reordered, plus "Did you look anything up?". Tell
students at consent that there is a follow-up, but not that it repeats the test.

**Logs:** completion, replays and seeks, check-question answer and confidence, time per block.

### 7.6 Hypotheses and analysis (pre-register on OSF before the first participant)

| H | Prediction | Status |
|---|---|---|
| **H1** | Matched > one-size (main effect of A), immediate and delayed, on level ≠ 2 trials | Confirmatory (C2) |
| **H2** | Tutorial-dialogue framework > plain exposition (main effect of B), immediate and delayed | Confirmatory (C3) |
| **H3** | The A effect is larger for novices (A × group) | Confirmatory test of the interaction; direction exploratory |
| H4 | Matched is rated "at the right level" more than one-size | Manipulation check |
| — | A × B; B × group; mental effort; efficiency (score per minute); replays; confidence calibration; preference; interview themes | Exploratory |

**Model:** a logistic GLMM on item-level correctness:

`correct ~ A * B * time + A:group + B:group + θ_pre_c + group + (1 + A + B | participant) + (1 | item)`

- Planned contrasts for H1–H3, Holm-corrected.
- Report odds ratios, differences in percentage points, and d_z from participant means.
- Rules to pre-register:
  - the level-2 sensitivity analysis;
  - exclude students who skip more than half the videos;
  - drop random slopes if the model doesn't converge (stated in advance);
  - missing delayed tests are handled by the mixed model, with attrition reported per cell.
- Write and run the analysis script on simulated data and the dry-run data **before** real data exists.

**How the template's §7.3 changes:** Ruffle&Riley's normalised gain needs a fixed pre-test on the same items. Ours is
adaptive, so report post and delayed scores per cell with θ as a covariate. If the mentor wants normalised gain, add a
short fixed pre-test per topic (≈ 5 min, a small testing effect).

**On the "is the full system better than what students do now?" question:**

- Report the learning from pre-check to post-test, and point to Study 2's comparison with state-of-the-art
  generators.
- Name the missing business-as-usual (slides-only) comparison as a limitation.
- Adding slides-only as a fifth condition would push the session past 90 min.

### 7.7 Sample size and recruitment

Within-subjects contrast, two-sided α = .05, power .80:

| Effect (d_z) | N needed |
|---|---|
| 0.5 | ≈ 34 |
| 0.45 | ≈ 41 |
| 0.4 | ≈ 51 |

- **Recommendation:** **N = 40** (20 novices + 20 experienced; 5 per rotation × group), detecting d_z ≈ 0.45.
  **Minimum N = 32** (d_z ≈ 0.51).
- Factor A changes the level by one step, so its true effect is probably smaller than the meta-analysis's 0.4–0.5.
  Say in the pre-registration that smaller effects will show as wide CIs.
- **After the dry run,** run a simulation-based power analysis with its variance estimates.
- **Recruitment:** NYUAD undergraduates aged 18+, in J-term, via CS mailing lists, posters and in-class announcements
  (with instructor permission). Group sessions of 6–8 make 40 students feasible in about a week.
- **Compensation:** $15 for session 1 + $5 for the delayed test = $20 × 40 = $800. The proposal budgets $600 + $135
  contingency **[sign-off: budget]**.

### 7.8 Ethics and dry run

- **IRB:**
  - HRPP-2026-151 covers the in-course semester study, not a lab study or an expert rating study.
  - Add both (and the pilot, if it isn't covered) to the revision now, or file an amendment or a new exempt protocol.
  - This is the **critical path**: winter break slows reviews.
  - Put the protocol number in paper §4.
- **Dry run:** 2–3 people (≥ 1 novice, ≥ 1 experienced), not counted in N. Check:
  1. The session fits in ≈ 90 min.
  2. The pre-check sends novices to L1 and experienced students to L3 on most topics.
  3. Post-test items are off the floor and ceiling.
  4. Logs record everything.
  5. The delayed-test link and reminders work.
  6. The analysis script runs end to end.

### 7.9 Fallback design (if dialogue isn't signed off as a contribution)

- **Conditions:** matched / one-size (L2) / slides-only for the same time, with dialogue fixed in every video.
- 6 topics, 2 per condition; N = 36 (6 orders × 6).
- **Hypotheses:** H1 matched > one-size (primary); H2 the A × group interaction; H3 matched > slides at the delay.
- Same measures and model, with `condition` in place of A and B.

---

## 8. What happens to the semester-long in-course study (IRB A/B)

It answers questions the lab study can't:

- use over weeks;
- whether levels track students across lectures (drift);
- trust after the novelty wears off;
- whether students keep using the app when it isn't graded.

It can't carry the core claims: Group A studies more, the outcome items are AI-written per course, and power is about
0.3 at 30–40 students. There are three options:

1. **Exploratory deployment**, reported descriptively, with no causal A-vs-B claim.
2. **Group A only.** This removes the need to build Group B, which isn't built (everyone defaults to "A" in
   `store.ts`). It needs an IRB amendment.
3. **Drop it** for the capstone, as future work. **Recommended given the AIED timeline.**

---

## 9. Deviations from the proposal (need advisor sign-off)

1. **The primary user study moves from a semester A/B RCT to a within-subjects lab study** (2×2: level × format) with
   a 1-week delay. The proposal rejected a non-personalized arm only on between-subjects feasibility.
2. **The two-character dialogue becomes a tested contribution (C3).** The proposal doesn't mention dialogue; it was
   added 2026-11-04. If it isn't approved, use §7.9.
3. **The control changes:** from "unmodified lecture recordings" to one-size and one-narrator versions of the same
   videos (no recordings exist). Slides-only appears only in the fallback design.
4. **H3 changes** from "gains after the Week 7 reassessment" to matched vs one-size. Drift becomes an exploratory
   field question.
5. **H2 (completion A vs B) is dropped** as a confirmatory test; engagement is reported within the studies.
6. **Expert review changes:** from 3 instructional designers rating 30 videos on the LASEV rubric alone, to 5–8
   subject instructors, blinded against Code2Video/TheoremExplainAgent. The rubric becomes Mayer principles + LASEV +
   fidelity + PIVOT items, plus level placement and a technical comparison. The LASEV ≥ 85% target is kept.
7. **Video length** is ~1.5–2 min, not 2–5 min.
8. **Compensation:** about $800 for students and $120 for experts, against the proposal's $600 and $50.
9. **Venue:** the work is written up for AIED 2027 in the Ruffle&Riley structure (pilot → refinements → expert →
   user).

---

## 10. Timeline (back from the unverified AIED 2027 dates: abstract ≈ Jan 22, paper ≈ Feb 1)

| When | What |
|---|---|
| **Nov 30–Dec 4** | Advisor sign-off (2×2 vs fallback, the §9 list). Check IRB coverage of the pilot and file the lab + expert addition. Lock the course and 8 KUs; get slide permission. Original characters. Merge pilot fixes; write the issue → change log. |
| Dec 1–12 | One-narrator switch; tag `aied-study-v1`. Cost estimate → OK → generate the 48 study videos plus the baseline and ablation videos. Fixed pre-check bank; instructor-written post-test. Draft paper §1–3. |
| Dec 7–Jan 8 | Technical comparison; expert sessions (remote is fine over winter break). Draft §4–5. |
| Jan 4–8 | Close the loop (§6.7); OSF pre-registration; dry run; analysis script on simulated data. Draft §6. |
| Jan 11–20 | 40 learner sessions in groups; delayed tests by ≈ Jan 27. Submit the abstract ≈ Jan 22. |
| Jan 27–Feb 1 | Run the pre-written analysis; write §7–9; submit. |

**Risks:**

- The IRB isn't approved by early January → fall back to a short paper (Studies 1–2), or a later venue.
- The levels don't separate in Study 2 → revise `LEVEL_BRIEF` and re-check, which costs about a week.

---

## 11. Decisions that are yours, in order of how much they change the plan

1. **Advisor sign-off on dialogue as a contribution:** 2×2 (recommended if approved) or the §7.9 fallback.
2. **IRB:** are the pilots covered, and can the lab + expert addition be filed this week?
3. **Course for Studies 2–3:** Data Structures (recommended) or Calculus.
4. **N:** 40 (recommended) or 32.
5. **Field study:** drop (recommended for the timeline) / exploratory / Group A only.
6. **Characters:** replace Peter/Stewie with original characters before any study footage (required).

---

## References

**Read in `Capstone/literature/`:**

- Yan et al. 2026, LASEV (arXiv 2602.11790)
- Chen, Lin & Shou 2025, Code2Video (arXiv 2510.01174; NeurIPS 2025 workshop per PIVOT's citation)
- Ma et al. 2026, PIVOT (arXiv 2609.24083; ACL Anthology pagination)
- Jo, Zhao, Liu & Suzuki 2025, Generative Lecture (arXiv 2512.21796)
- Stavrinou et al. 2025, ReelEd (CHIGreece '25)
- Hettiarachchi et al. 2025, Adaptive Microlearning (ICAC 2025, doi 10.1109/ICAC69156.2025.11361504)
- Shu et al. 2025, AI-Generated Instructional Videos systematic review (CSTE)
- Rammuni Silva et al. 2025, LLM approaches to Manim (INISTA)
- Park et al. 2025, SciTalk (arXiv 2504.18805)
- Timande et al. 2025, GenAI pedagogical framework (IDICAIHEI)
- Villegas-Ch et al. 2024, Adaptive Syllabus (IEEE Access)
- AI-Driven Personalized Microlearning Framework (Wiley CAE 2025)
- AI Educational Video Creation Methodology (TALE 2025)
- Yu et al. 2024, Education From Short Video (ISPA)
- Furst & Venkateshwaran 2026, Stan (arXiv 2603.04657)

**Template and structure:**

- Schmucker, Xia, Azaria & Mitchell 2024, Ruffle&Riley, AIED 2024 (arXiv 2404.17460), `~/Downloads/AIED_Example_1.pdf`

**Found in the search:**

- Choi et al. 2024, VIVID: human-AI collaborative authoring of vicarious dialogues from lecture videos — https://arxiv.org/abs/2403.09168
- Baek, Kim & Kwak 2026, PedaCo-Gen, CHI EA '26 — https://doi.org/10.1145/3772363.3798741 · https://arxiv.org/html/2602.19623
- Ku et al. 2025, TheoremExplainAgent, ACL 2025 — https://aclanthology.org/2025.acl-long.332
- Leiker et al. 2023, synthetic learning videos, AIED 2023 — https://arxiv.org/abs/2304.03784
- Netland et al. 2025, human-made vs AI-generated teaching videos, *Computers & Education* 224 — https://www.sciencedirect.com/science/article/pii/S0360131524001787
- Xu 2025, recorded vs AI-generated instructional videos, *BJET* — https://bera-journals.onlinelibrary.wiley.com/doi/10.1111/bjet.13530
- Students prefer personalized AI-generated videos, *Scientific Reports* 2026 — https://www.nature.com/articles/s41598-026-52798-9
- Curious Shorts, CHI '25 — https://dl.acm.org/doi/10.1145/3706598.3713951
- Bespoke (arXiv 2609.26540) — https://arxiv.org/pdf/2609.26540
- AutoLectures (arXiv 2505.02966) — https://arxiv.org/abs/2505.02966
- EduIllustrate (arXiv 2604.05005) — https://arxiv.org/pdf/2604.05005
- EduPanel, a three-agent LLM judge for teaching videos (arXiv 2607.18529) — https://arxiv.org/pdf/2607.18529
- Dialogue TTS lessons (arXiv 2607.12235, 2608.20822) — https://arxiv.org/pdf/2607.12235 · https://arxiv.org/pdf/2608.20822
- Tetzlaff et al. 2025, expertise reversal meta-analysis, *Learning and Instruction* — https://www.researchgate.net/publication/390916755_A_cornerstone_of_adaptivity_-_A_meta-analysis_of_the_expertise_reversal_effect
- Sundararajan & Adesope 2020, seductive details meta-analysis, *Educ. Psych. Review* (doi 10.1007/s10648-020-09522-4)
- Muller et al. 2008, *J. Computer Assisted Learning* 24:144–155
- Graesser, Person & Magliano 1995, collaborative dialogue patterns in naturalistic one-to-one tutoring, *Applied Cognitive Psychology* 9:495–522 (the five-step frame)
- Craig, Sullins, Witherspoon & Gholson 2006, the deep-level-reasoning-question effect in vicarious learning, *Cognition and Instruction* 24(4):565–591 (doi 10.1207/s1532690xci2404_4)
- Kendeou, Walsh, Smith & O'Brien 2014, knowledge revision processes in refutation texts, *Discourse Processes* 51(5–6):374–397 (doi 10.1080/0163853X.2014.913961)
- Framework notes and sources as checked: `research_notes/dialogue-framework.md` (abstracts only; read the PDFs before quoting effect sizes)
- Chi, Roy & Hausmann 2008, *Cognitive Science* 32(2):301–341 — https://api.crossref.org/works/10.1080%2F03640210701863396
- Students and LLM hallucinations — https://peer.asee.org/evaluating-engineering-students-detection-of-hallucinations-in-large-language-model-solutions.pdf · https://arxiv.org/pdf/2602.17671
- AIED 2026 call for papers (dates used to estimate 2027) — https://aied.aied-conference.cloud.edu.au/2026/call-for-paper

**Standard instruments:**

- Mayer 2020, *Multimedia Learning* (3rd ed.)
- Paas 1992 (mental effort)
- Jian, Bisantz & Drury 2000 (trust)
- Brooke 1996 (SUS)
- Krippendorff 2004 (α)
- Braun & Clarke 2006/2019 (thematic analysis)
