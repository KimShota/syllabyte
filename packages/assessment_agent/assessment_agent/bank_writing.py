"""
Writing one KU's three bank items (plan/per-ku-profiling-plan.md D4) with an LLM, checked by the critic. Used by
scripts/build_item_bank.py for the dev course and by the upload worker for each uploaded deck
(plan/slide-uploads-plan.md); assessment_agent/bank.py turns the result into `Item`s.
"""

from __future__ import annotations

from collections.abc import Callable

from syllabyte_common.llm import structured, text_block
from syllabyte_common.models import KnowledgeUnit, RunManifest, scope_lines

from assessment_agent.bank import (
    MAX_BLOCK_LINES,
    MAX_OPTION_WORDS,
    MAX_STEM_WORDS,
    TIER_BLOOM,
    TIERS,
    BankMCQ,
    KuBankGen,
    stem_problems,
)
from assessment_agent.item_writing import ITEM_SYSTEM, critic_pass, generate_with_critic, mcq_text
from assessment_agent.precheck_quality import precheck_bank_problems, precheck_problems

_STEM_RULE = "- The stem is concise and self-contained; include the data and assumptions needed to answer."
assert _STEM_RULE in ITEM_SYSTEM, "item_writing.ITEM_SYSTEM changed; update the stem rule here"
_NEW_STEM_RULE = (
    f"- Short: students read it on a phone. The stem is self-contained; aim for about 25 words and never exceed {MAX_STEM_WORDS} (a formula counts as one word; "
    f"a fenced code/data block of at most {MAX_BLOCK_LINES} lines doesn't count): one short setup, then the question. Cut every word the "
    "task does not need. If it sets up a situation or states a claim, the question comes after it, and it always ends with a question "
    f"mark. Options are short phrases, never more than {MAX_OPTION_WORDS} words each."
)
# Pilot students worked pre-check sums out on paper (2026-12-03): a phone check is answered in the head.
NO_PAPER = (
    "- Answerable in the head, without pen and paper, in about half a minute: at most one or two steps of mental arithmetic on "
    "small, round numbers. Never ask for a multi-step calculation, a long sum, a derivation or anything a student would work "
    "out on paper; ask instead which setup, expression or method is right, for an estimate, or for a value read off a figure."
)
FIGURE_RULE = (
    "- figure: draw what the student must look at instead of spelling it out. A graph or tree's nodes and edges, a function's "
    "or distribution's shape, or more than about four data values go in the figure, never listed in the stem (not 'A→B, B→C, "
    "...'). A question with nothing to look at has kind none, with the figure's other fields empty. Use it instead of a long verbal setup. Give its data exactly (code draws it, so every number must be the "
    "one you mean): a chart has series of x and y values, or a curve as expr, y as a Python expression in x; a graph has "
    "nodes and edges; fields a figure doesn't use stay empty ("" or []). The stem refers to it as the graph or the chart and doesn't repeat its numbers. Labels are short, and "
    "it must not show or label the answer."
)
_BLOCK_RULE = "Supply a matrix, graph edge list or data table as a small fenced text block when needed; never refer to an absent diagram."
assert _BLOCK_RULE in ITEM_SYSTEM, "item_writing.ITEM_SYSTEM changed; update the block rule here"
_NEW_BLOCK_RULE = ("Supply a matrix or small data table as a fenced text block when needed, and a graph, network, chart or curve as "
                   "the figure; never refer to a diagram that isn't there.")
BANK_SYSTEM = "\n".join(
    l.replace(_STEM_RULE, _NEW_STEM_RULE)  # keeps what follows on the line: "Do not say 'according to the slide'…"
    .replace(_BLOCK_RULE, _NEW_BLOCK_RULE)
    for l in ITEM_SYSTEM.splitlines()
    if not l.startswith(("- difficulty_prior", "- hint:"))
) + "\n- Set hint=null. Pre-checks measure prior understanding; do not provide hints or teach the answer in the stem.\n" + NO_PAPER + "\n" + FIGURE_RULE


TIER_TASKS = {
    "basic": "- basic: recognize one fact, definition or simple example of the idea, so a student who learned it elsewhere can answer. Do not require a multi-step calculation or diagnose a design failure at this tier.",
    "applied": "- applied: handle a new case in the slides' own setting: classify it, choose the right method or expression for it, read it (from a figure, if that is quicker than words), or work it out in one or two mental steps. It must need more than the basic question's lookup, and must not be the same lookup with another value.",
    "advanced": '- advanced: judge a claim or design, spot what is wrong with an argument, or predict what changes when a condition changes. Vary the shape across units; do not always open with "A colleague claims".',
}
STAY_IN_SLIDES = (
    "The student takes this check BEFORE the lecture and has never seen these slides. Test the ideas the slides teach, "
    "never the slides themselves: the stem, the options, the explanation and the hint must all make sense to someone who "
    "has not seen them. Never rely on a slide or an absent diagram, figure, panel, chart, plot, table or image (the figure you "
    "attach in `figure` is not absent: the student sees it with the question), and never name an "
    "example, dataset or story the way the slides do (\"the house example\", \"the robot\"). When a question needs a "
    "case, describe it fully in the stem, briefly: retell the slides' own case, or use a short new case in the same "
    "setting, so long as answering it needs only the idea the slides teach and nothing from another domain. Where the "
    "slides state a number, rule or definition, preserve its meaning and notation. Standard CS and mathematical "
    "notation is allowed, including variables, Greek letters, equations, quantifiers and code. Define problem-specific "
    "symbols and supply necessary domains, dimensions and assumptions without teaching the answer. Avoid private "
    "course labels or names of people unless needed to identify the concept. "
    "Standard topic terms such as stack or queue can be the knowledge being tested; leave their definitions for the "
    "post-check explanation. Test one idea per question: the right option makes one point, not two joined together, and every wrong option "
    "is wrong as a whole, not partly true. Do not state, define or explain the target rule in the stem when knowing "
    "that rule is what the question tests. Supply the scenario and necessary data, but leave the reasoning to the student. "
    "Use standard technical terms when their meaning is the knowledge being tested; do not explain them in a way that "
    "reveals which option is correct. Favor transferable understanding of the topic over recalling slide wording or trivia."
)
WRONG_OPTIONS = "Wrong options: each must be a plausible misconception about this idea. Never make a wrong option restate the claim the question asks the student to evaluate, never make it a true statement, and a negation is appropriate when distinguishing a proposition from its negation is the skill being tested."
SAME_LENGTH_OPTIONS = (
    "Options: keep them comparable in specificity and avoid wording that reveals the answer. "
    "Do not pad mathematical expressions or code to equalize their character counts. Quantifiers and absolute words "
    "such as always, never, only and none are allowed when their truth is the concept being tested. "
    "Do not give the wrong options away with irrelevant absolutes or give only the key an explanatory clause. "
    "All three answers must be semantically distinct: check algebraic equivalence and code behavior, not just wording."
)
EXPLANATION_AND_HINT = (
    "Set hint=null: diagnostic pre-checks have no hints. The explanation is one or two complete sentences in plain "
    "words, ending in a full stop or question mark, with nothing after it. It is feedback for after the check, never information for the stem."
)
# what the critic adds for a pre-check question, on top of its usual checks of the key and the wrong options
PRECHECK_CRITIC_CHECKS = (
    "These are pre-lecture questions, so also check: (5) someone who has never seen the slides can understand the stem "
    "and options (no dependence on a slide or an absent figure, diagram, plot or table, and no example named the way the slides name "
    "it); (6) the keyed option does not stand out by being longer, more detailed or more hedged than the others, and the "
    "wrong options are not marked out by irrelevant qualifiers. Different formula lengths and necessary quantifiers "
    "are not giveaways; "
    f"(7) the stem is at most {MAX_STEM_WORDS} words (a formula counts as one), each option at most {MAX_OPTION_WORDS}, and the "
    "stem includes all needed context; "
    "(8) the question tests one idea: the key does not bundle two points, and no wrong option is partly true; "
    "(9) standard CS and mathematical notation is allowed. Verify the meaning, domains, dimensions, quantifiers and "
    "code semantics, and ensure problem-specific symbols are defined. Standard technical terms may name the "
    "knowledge being tested: do not require the stem to define those terms; "
    "(10) the explanation consists of clean, complete sentences with no stray "
    "characters, and hint is null; (11) the stem does not teach, define or repeat the target rule or give the correct "
    "option away through a wording match; it tests the student's existing understanding; (12) the task matches its "
    "stated tier: basic is recognition/understanding, applied uses a concrete case, advanced judges or predicts; "
    "(13) questions test ideas from this knowledge unit, not incidental slide trivia, and one question does not "
    "reveal the answer to another in the bank; "
    "(14) it can be answered in the head, without pen and paper: reject one that needs more than one or two mental "
    "arithmetic steps on small numbers, or intermediate results written down; "
    "(15) a figure, if attached, is one the question needs, agrees with the stem, does not show or label the answer, and "
    "its data make the keyed answer right (it is given as data; code draws exactly that); a stem that lists a graph's edges or "
    "a run of data values in words should have drawn them as the figure. "
    "Reject a question for a genuine cue or tier mismatch."
)


def bank_prompt(ku: KnowledgeUnit, prereq_titles: list[str], slide_text: str, extra: str = "") -> str:
    prereq = "; ".join(prereq_titles) if prereq_titles else "none"
    tiers = "\n".join(f"- {t} ({TIER_BLOOM[t]})" for t in TIERS)
    return f"""Knowledge unit: {ku.title}
Summary: {ku.summary}
Bloom level the course analysis gave this unit: {ku.bloom_level}
It builds on: {prereq}
{scope_lines(ku, "questions")}
Write THREE questions about this knowledge unit for a pre-test of what a student already knows, one per tier:
{tiers}

{TIER_TASKS["basic"]}
{TIER_TASKS["applied"]}
{TIER_TASKS["advanced"]}
The three tiers must call for different kinds of thinking, not just different wording, and must be independent: answering one must not give away another, and none may reuse another's wording or options.

{STAY_IN_SLIDES}

{WRONG_OPTIONS}

{SAME_LENGTH_OPTIONS}

{EXPLANATION_AND_HINT}

Set `slides` to the slide numbers that support the questions (one list for all three).
Set `ku_difficulty` from -2 (very easy) to 2 (hard): how hard is this CONCEPT for a student meeting it for the first time. Rate the concept, not your questions; the three tiers are spread apart automatically.

Slides (text and images follow):
{slide_text}{extra}"""


def write_ku_bank(
    ku: KnowledgeUnit,
    prereq_titles: list[str],
    material: tuple[str, list[dict]],
    *,
    model: str,
    critic_model: str,
    manifest: RunManifest,
    log: Callable[[str], None] = print,
    strict: bool = False,
    avoid: list[str] | None = None,
) -> tuple[KuBankGen, list[dict]]:
    """The KU's three items and the critic's remaining flags. `material`: the KU's slides as text and image blocks."""

    def ask(extra: str) -> KuBankGen:
        previous = "\nAlready saved questions; ask independently and avoid repeating their stems:\n" + "\n".join(avoid) if avoid else ""
        return structured(
            schema=KuBankGen, content=[text_block(bank_prompt(ku, prereq_titles, material[0], previous + extra)), *material[1]],
            system=BANK_SYSTEM, stage="item_bank", ku_id=ku.id, model=model, max_tokens=6000, manifest=manifest,
        )

    def make(extra: str) -> KuBankGen:
        g = ask(extra)
        problems = precheck_bank_problems(g) if strict else stem_problems(g)
        if problems:
            log(f"  {ku.id}: {problems} — asking again once")
            g = ask(extra + "\n\nYour previous attempt had problems. Fix them:\n" + "\n".join(f"- {p}" for p in problems))
        return g

    def describe(g: KuBankGen) -> str:
        return "\n".join(f"Tier: {t} ({TIER_BLOOM[t]})\n" + mcq_text(f"as-{ku.id}-{t}", getattr(g, t)) for t in TIERS)

    if strict:
        return _write_strict_bank(ku, prereq_titles, material, make=make, model=model, critic_model=critic_model,
                                  manifest=manifest, log=log, avoid=avoid)

    gen, flags = generate_with_critic(
        make=make, describe=describe, ids_of=lambda g: [f"as-{ku.id}-{t}" for t in TIERS], material=material,
        stage=f"bank_{ku.id}", model=critic_model, manifest=manifest, log=log, critic_checks=PRECHECK_CRITIC_CHECKS, require_all_verdicts=strict,
    )
    # anything the retry did not fix stays visible on the review sheet
    problems = stem_problems(gen)
    flags += [{"id": f"as-{ku.id}-{p.split(':')[0]}", "issue": p.split(': ', 1)[1]} for p in problems]
    return gen, flags


# How many times one flagged tier is rewritten on its own before the bank is refused.
MAX_TIER_REWRITES = 2


def tier_prompt(ku: KnowledgeUnit, prereq_titles: list[str], slide_text: str, gen: KuBankGen, tier: str, issues: list[str],
                previous: str = "") -> str:
    """Rewrite one tier's question; the bank's other two questions are approved and stay."""
    prereq = "; ".join(prereq_titles) if prereq_titles else "none"
    others = "\n".join(f"Tier: {t} ({TIER_BLOOM[t]})\n" + mcq_text(f"as-{ku.id}-{t}", getattr(gen, t)) for t in TIERS if t != tier)
    problems = "\n".join(f"- {i}" for i in issues)
    return f"""Knowledge unit: {ku.title}
Summary: {ku.summary}
Bloom level the course analysis gave this unit: {ku.bloom_level}
It builds on: {prereq}
{scope_lines(ku, "questions")}
You are rewriting ONE question of a three-tier pre-test of what a student already knows: the {tier} tier ({TIER_BLOOM[tier]}).
{TIER_TASKS[tier]}

The other two questions are approved and stay as they are. Yours must be independent of them: it must not give away their answers, and must not reuse their wording or options.
{others}

The {tier} question a reviewer rejected:
{mcq_text(f"as-{ku.id}-{tier}", getattr(gen, tier))}

Problems to fix:
{problems}

Write a new {tier} question that has none of these problems. It may test a different case of the same idea.

{STAY_IN_SLIDES}

{WRONG_OPTIONS}

{SAME_LENGTH_OPTIONS}

{EXPLANATION_AND_HINT}

Slides (text and images follow):
{slide_text}{previous}"""


def _write_strict_bank(
    ku: KnowledgeUnit, prereq_titles: list[str], material: tuple[str, list[dict]], *, make, model: str, critic_model: str,
    manifest: RunManifest, log: Callable[[str], None], avoid: list[str] | None,
) -> tuple[KuBankGen, list[dict]]:
    """A pre-check bank where a flagged question is rewritten on its own: approved questions are kept, never regenerated
    (regenerating all three gave the good ones a fresh chance to fail). The reviewer sees the whole bank, so it can still
    catch one question giving another away, but judges only the questions still under review. A question still flagged
    after MAX_TIER_REWRITES rewrites comes back with its flags."""
    ids = {t: f"as-{ku.id}-{t}" for t in TIERS}
    tier_of = {v: k for k, v in ids.items()}
    previous = "\nAlready saved questions; ask independently and avoid repeating their stems:\n" + "\n".join(avoid) if avoid else ""

    def review(gen: KuBankGen, checking: list[str], suffix: str) -> dict[str, list[str]]:
        text = "\n".join(
            f"Tier: {t} ({TIER_BLOOM[t]})" + ("" if t in checking else " [already approved; context only, do not judge]")
            + "\n" + mcq_text(ids[t], getattr(gen, t)) for t in TIERS
        )
        checked = [ids[t] for t in checking]
        verdicts = critic_pass(text, material[0], material[1], checked, stage=f"bank_{ku.id}_{suffix}", model=critic_model,
                               manifest=manifest, checks=PRECHECK_CRITIC_CHECKS)
        issues: dict[str, list[str]] = {}
        for v in verdicts:
            if v.id not in tier_of:  # not a question of this bank
                issues.setdefault(checking[0], []).append("The review contains an unknown question ID.")
            elif v.id in checked and not v.ok:
                issues.setdefault(tier_of[v.id], []).append(v.issue or "unresolved issue")
        for t in checking:
            if sum(v.id == ids[t] for v in verdicts) != 1:
                issues.setdefault(t, []).append("The reviewer must return exactly one verdict for this question.")
        for p in precheck_bank_problems(gen):  # rule checks on the whole bank, e.g. a rewritten stem repeating another
            tier, problem = p.split(": ", 1)
            issues.setdefault(tier, []).append(problem)
        return {t: issues[t] for t in TIERS if t in issues}

    def rewrite(gen: KuBankGen, tier: str, issues: list[str]) -> KuBankGen:
        def ask(extra_issues: list[str]) -> BankMCQ:
            return structured(
                schema=BankMCQ, content=[text_block(tier_prompt(ku, prereq_titles, material[0], gen, tier, issues + extra_issues, previous)), *material[1]],
                system=BANK_SYSTEM, stage="item_bank_rewrite", ku_id=ku.id, model=model, max_tokens=3000, manifest=manifest,
            )

        q = ask([])
        if problems := precheck_problems(q):
            q = ask(problems)
        return gen.model_copy(update={tier: q})

    gen = make("")
    flagged = review(gen, list(TIERS), "critic")
    for n in range(1, MAX_TIER_REWRITES + 1):
        if not flagged:
            break
        log(f"  {ku.id}: rewriting only {list(flagged)} (round {n})")
        for tier, issues in flagged.items():
            gen = rewrite(gen, tier, issues)
        flagged = review(gen, list(flagged), f"critic{n + 1}")
    # the caller decides: the app's bank job publishes the approved tiers and gives up the flagged ones alone
    # (ingestion_agent/upload_jobs.py run_question_bank_job)
    return gen, [{"id": ids[t], "issue": i} for t, issues in flagged.items() for i in issues]
