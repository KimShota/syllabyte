"""
The upload worker's jobs (plan/slide-uploads-plan.md), each a function of what the server sends:

    syllabus    read the syllabus, then (only for a new course) its schedule: topic hints for placing decks
    deck_read   convert, render and key a deck, then (unless the course already has it) say what it teaches (V1)
    placement   the teaching order of the new decks among the course's lectures (V1)
    deck        the deck's KUs (with the earlier lectures' KUs as context), each with its tier difficulties (V4)
    question    one question on a KU at a tier, checked by the critic (V4)
    question_bank three independent difficulty tiers on a KU, generated and reviewed together before the pre-check
    link_pass   links from later lectures' KUs to a lecture that arrived after them (U7)

The results are JSON the server stores as they are: a deck's result is the `DeckResult` of
packages/core/src/logic/assemble.ts, a question an `Item`.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from assessment_agent.bank import assemble_ku_items, balance_positions, tier_difficulties, validate_bank
from assessment_agent.bank_writing import write_ku_bank
from assessment_agent.item_writing import slides_material
from assessment_agent.question_writing import QuestionGen, question_item, write_question
from assessment_agent.precheck_quality import require_approved
from curriculum_alignment_agent.deck_kus import EarlierKu, UploadKU, extract_deck_kus, find_links, write_teasers
from syllabyte_common.learner import Item
from syllabyte_common.llm import CACHE_READ_SHARE, DEFAULT_MODEL, PRICE_PER_MTOK
from syllabyte_common.models import RunManifest, SlideDeck, with_correction

from ingestion_agent.placement import place_decks, read_deck_content
from ingestion_agent.uploads import read_deck, read_schedule, read_syllabus

Log = Callable[[str], None]


def _material(ku: UploadKU, slides) -> tuple[str, list[dict]]:
    """The KU's slides as text and images, with its correction, for the question writer and its critic."""
    text, images = slides_material(slides)
    return with_correction(ku, text), images


def run_syllabus_job(path: str | Path, *, is_new: Callable[[str], bool], model: str = DEFAULT_MODEL, manifest: RunManifest | None = None) -> dict:
    """`is_new(key)` asks the server whether this syllabus starts a new course; only then is its lecture list read."""
    read = read_syllabus(path)
    out: dict = {"key": read.key, "text": read.text}
    if is_new(read.key):
        schedule = read_schedule(read.text, model=model, manifest=manifest)
        out["schedule"] = schedule.model_dump()
    return out


def run_deck_read_job(
    path: str | Path, work_dir: str | Path, deck_name: str, *, payload: dict | None = None, model: str | None = None,
    manifest: RunManifest | None = None,
) -> dict:
    """payload: file_name, course_name, known_keys (the course's decks' content keys). A deck the course already has
    is not read by the model: it costs nothing."""
    payload = payload or {}
    read, deck = read_deck(path, work_dir, deck_name)
    out = read.model_dump()
    if read.content_key in set(payload.get("known_keys", [])) or "course_name" not in payload:
        return out
    kw = {"model": model} if model else {}
    summary = read_deck_content(deck, file_name=payload.get("file_name", ""), course_name=payload["course_name"], manifest=manifest, **kw)
    return out | {"summary": summary.model_dump()}


def run_placement_job(payload: dict, *, model: str | None = None, manifest: RunManifest | None = None) -> dict:
    """payload: course_name, topics, lectures ({id, title, summary} in order), new ({id, file_name, title, summary,
    lecture_number})."""
    kw = {"model": model} if model else {}
    out = place_decks(course_name=payload["course_name"], topics=payload.get("topics", []), lectures=payload.get("lectures", []), new=payload["new"], manifest=manifest, **kw)
    return out.model_dump()


def run_question_job(
    payload: dict, deck: SlideDeck, *, model: str = DEFAULT_MODEL, critic_model: str | None = None, manifest: RunManifest | None = None,
    log: Log = print,
) -> dict:
    """payload: item_id, ku (an UploadKU dict), prereq_titles, tier, beta, target_index, avoid (stems already written
    on the KU). `deck`: the KU's deck, rendered."""
    manifest = manifest or RunManifest(run_id=f"question-{payload['item_id']}")
    ku = UploadKU.model_validate(payload["ku"])
    by_n = {s.slide_number: s for s in deck.slides}
    slides = [by_n[n] for n in sorted({r.slide_number for r in ku.source_refs}) if n in by_n] or deck.slides[:3]
    gen, flags = write_question(
        ku, payload.get("prereq_titles", []), payload["tier"], _material(ku, slides), avoid=payload.get("avoid", []),
        model=model, critic_model=critic_model or model, manifest=manifest, log=log,
    )
    require_approved(flags)
    if not gen.slides or any(n not in by_n for n in gen.slides):
        raise ValueError("The question must cite pages from its own deck.")
    item = question_item(payload["item_id"], ku.id, payload["tier"], gen, beta=payload["beta"], target_index=payload.get("target_index", 0), deck_name=deck.name)
    return {"item": item.model_dump(mode="json"), "flags": flags, "cost_usd": round(manifest.total_cost_usd(PRICE_PER_MTOK, CACHE_READ_SHARE), 4)}


def run_question_bank_job(
    payload: dict, deck: SlideDeck, *, model: str = DEFAULT_MODEL, critic_model: str | None = None,
    manifest: RunManifest | None = None, log: Log = print,
) -> dict:
    """One generation and joint review for a KU's three tiers. The tiers the review approved are published; a tier still
    flagged after its rewrites is given up on its own (`given_up`, with the review's issues), so one question that can't
    pass doesn't throw away the ones that did (in the 2026-11-19 pilot test, 3 of the 4 refused banks had two approved
    tiers). Only a bank with no approved tier fails, as before."""
    ku = UploadKU.model_validate(payload["ku"])
    manifest = manifest or RunManifest(run_id=f"question-bank-{ku.id}")
    by_n = {slide.slide_number: slide for slide in deck.slides}
    slides = [by_n[n] for n in sorted({r.slide_number for r in ku.source_refs}) if n in by_n] or deck.slides[:3]
    gen, flags = write_ku_bank(ku, payload.get("prereq_titles", []), _material(ku, slides), model=model,
        critic_model=critic_model or model, manifest=manifest, log=log, strict=True, avoid=payload.get("avoid", []))
    issues: dict[str, list[str]] = {}
    for f in flags:
        issues.setdefault(str(f.get("id", "")).rsplit("-", 1)[-1], []).append(str(f.get("issue", "unresolved issue")))
    approved = [q for q in payload["questions"] if q["tier"] not in issues]
    if not approved or set(issues) - {q["tier"] for q in payload["questions"]}:
        require_approved(flags)  # nothing passed (or a flag names no tier of this bank): the bank fails
    if not gen.slides or any(n not in by_n for n in gen.slides):
        raise ValueError("The question bank must cite pages from its own deck.")
    items = [question_item(q["item_id"], ku.id, q["tier"], QuestionGen(question=getattr(gen, q["tier"]), slides=gen.slides),
        beta=q["beta"], target_index=q["target_index"], deck_name=deck.name).model_dump(mode="json") for q in approved]
    given_up = [{"tier": q["tier"], "issue": "; ".join(issues[q["tier"]])} for q in payload["questions"] if q["tier"] in issues]
    for g in given_up:
        log(f"  {ku.id}: {g['tier']} given up after its rewrites; the other tiers are published ({g['issue'][:200]})")
    return {"items": items, "given_up": given_up, "flags": [], "cost_usd": round(manifest.total_cost_usd(PRICE_PER_MTOK, CACHE_READ_SHARE), 4)}


def deck_bank(
    kus: list[UploadKU], deck: SlideDeck, titles: dict[str, str], *, model: str, critic_model: str, manifest: RunManifest, log: Log = print,
) -> tuple[list[Item], list[dict]]:
    """Three items per KU from its own slides (D4), answers balanced, checked as a bank."""
    by_n = {s.slide_number: s for s in deck.slides}
    items: list[Item] = []
    flags: list[dict] = []
    for ku in kus:
        slides = [by_n[n] for n in sorted({r.slide_number for r in ku.source_refs}) if n in by_n] or deck.slides[:3]
        prereqs = [titles[p] for p in ku.prerequisites if p in titles]
        gen, ku_flags = write_ku_bank(ku, prereqs, _material(ku, slides), model=model, critic_model=critic_model, manifest=manifest, log=log)
        items += assemble_ku_items(ku.id, "", gen, deck_name=deck.name)
        flags += ku_flags
    balance_positions(items, [k.id for k in kus])
    problems = validate_bank(items, [k.id for k in kus])
    if problems:
        raise RuntimeError("the item bank is not usable: " + "; ".join(problems))
    return items, flags


def run_deck_job(
    payload: dict, pdf_path: str | Path, work_dir: str | Path, *, model: str = DEFAULT_MODEL, critic_model: str | None = None,
    manifest: RunManifest | None = None, log: Log = print,
) -> dict:
    """payload: deck_id, course_name, syllabus_text, lecture_n, lecture_title, earlier (EarlierKu dicts), taken_ids;
    bank: true to also write the full item bank (before V4; questions are now written as checks need them)."""
    manifest = manifest or RunManifest(run_id=f"deck-{payload['deck_id']}")
    _, deck = read_deck(pdf_path, work_dir, payload["deck_id"])
    earlier = [EarlierKu.model_validate(k) for k in payload.get("earlier", [])]
    plan_record: dict = {}
    kus = extract_deck_kus(
        course_name=payload["course_name"], syllabus_text=payload["syllabus_text"], lecture_n=payload["lecture_n"],
        lecture_title=payload["lecture_title"], deck=deck, earlier=earlier, taken_ids=set(payload.get("taken_ids", [])),
        model=model, manifest=manifest, plan_record=plan_record,
    )
    for f in plan_record.get("flags", []):
        log(f"deck {payload['deck_id']}: lecture plan: {f}")
    # a deck with nothing to teach (a review session's announcement) is a lecture without KUs, so without a check
    items: list[Item] = []
    flags: list[dict] = []
    if kus and payload.get("bank"):
        titles = {k.id: k.title for k in earlier} | {k.id: k.short_title for k in kus}
        log(f"deck {payload['deck_id']}: {len(kus)} KUs; writing the item bank")
        items, flags = deck_bank(kus, deck, titles, model=model, critic_model=critic_model or model, manifest=manifest, log=log)
    else:
        log(f"deck {payload['deck_id']}: {len(kus)} KUs" if kus else f"deck {payload['deck_id']}: nothing to teach, no KUs")
    # the lecture page shows these while the check's questions are written; none is fine (titles alone)
    teasers = write_teasers(kus, model=model, manifest=manifest)
    return {
        "kus": [k.model_dump(mode="json") | {"tier_difficulty": tier_difficulties(k.difficulty)}
                | ({"teaser": teasers[k.id]} if k.id in teasers else {}) for k in kus],
        "items": [i.model_dump(mode="json") for i in items],
        "flags": flags,
        "lecture_plan": plan_record,
        "cost_usd": round(manifest.total_cost_usd(PRICE_PER_MTOK, CACHE_READ_SHARE), 4),
    }


def run_link_pass_job(payload: dict, *, model: str = DEFAULT_MODEL, manifest: RunManifest | None = None) -> dict:
    """payload: course_name, new_kus and later_kus (EarlierKu dicts)."""
    links = find_links(
        course_name=payload["course_name"],
        new_kus=[EarlierKu.model_validate(k) for k in payload["new_kus"]],
        later_kus=[EarlierKu.model_validate(k) for k in payload["later_kus"]],
        model=model, manifest=manifest,
    )
    return {"links": [l.model_dump() for l in links]}
