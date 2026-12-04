"""
Step 4 of plan/lecture-objectives-plan.md: re-extract lectures with the lecture plan step and compare with the units
they had before. API calls: extraction, the slip check and the plan, about $0.30-0.50 a lecture.

Each lecture is a folder holding input.json: course_name, syllabus_text, lecture_n, lecture_title, pdf (a copy of
the deck), before_kus (the units the old extraction made). Writes candidates.json (the new extraction, before the
plan), after.json (the final units), record.json (the plan's record) and the folder's report.md; then report.md for
all the folders under the root.

    .venv/bin/python scripts/lecture_plan_compare.py runs/lecture-plan [name ...]
"""

from __future__ import annotations

import json
import sys
import time
from itertools import combinations
from pathlib import Path

from curriculum_alignment_agent import lecture_plan
from curriculum_alignment_agent.deck_kus import extract_deck_kus
from ingestion_agent.uploads import read_deck
from syllabyte_common.llm import CACHE_READ_SHARE, PRICE_PER_MTOK
from syllabyte_common.models import RunManifest


def slides_of(k: dict) -> tuple[int, ...]:
    return tuple(sorted({r["slide_number"] for r in k.get("source_refs", [])}))


def same_slide_pairs(kus: list[dict]) -> list[tuple[str, str]]:
    return [(a["id"], b["id"]) for a, b in combinations(kus, 2) if slides_of(a) and slides_of(a) == slides_of(b)]


def run(folder: Path) -> dict:
    inp = json.loads((folder / "input.json").read_text())
    manifest = RunManifest(run_id=f"lecture-plan-{folder.name}")
    _, deck = read_deck(folder / inp["pdf"], folder / "work", folder.name)

    seen: dict = {}
    real = lecture_plan.plan_lecture

    def capture(candidates, *a, **kw):
        seen["candidates"] = [c.model_dump(mode="json") for c in candidates]
        return real(candidates, *a, **kw)

    lecture_plan.plan_lecture = capture
    record: dict = {}
    t0 = time.time()
    try:
        kus = extract_deck_kus(
            course_name=inp["course_name"], syllabus_text=inp["syllabus_text"], lecture_n=inp["lecture_n"],
            lecture_title=inp["lecture_title"], deck=deck, earlier=[], taken_ids=set(), manifest=manifest,
            plan_record=record,
        )
    finally:
        lecture_plan.plan_lecture = real
    after = [k.model_dump(mode="json") for k in kus]
    cost = manifest.total_cost_usd(PRICE_PER_MTOK, CACHE_READ_SHARE)
    (folder / "candidates.json").write_text(json.dumps(seen.get("candidates", []), indent=1, ensure_ascii=False))
    (folder / "after.json").write_text(json.dumps(after, indent=1, ensure_ascii=False))
    (folder / "record.json").write_text(json.dumps(record, indent=1, ensure_ascii=False))
    (folder / "manifest.json").write_text(manifest.model_dump_json(indent=1))

    pages = [s.slide_number for s in deck.slides]
    left = {s["slide"] for s in record.get("left_out", [])}
    content = len([n for n in pages if n not in left])
    cited = {n for k in after for n in slides_of(k)}
    summary = {
        "name": folder.name, "lecture": inp["lecture_title"], "slides": len(pages), "content_slides": content,
        "before": len(inp["before_kus"]), "candidates": len(seen.get("candidates", [])), "after": len(after),
        "applied": record.get("applied", False),
        "coverage": round(100 * len([n for n in pages if n in cited or n in left]) / len(pages)) if pages else 0,
        "same_slides_before": same_slide_pairs(inp["before_kus"]), "same_slides_after": same_slide_pairs(after),
        "single_cover": [k["id"] for k in after if len(k.get("covers", [])) <= 1],
        "two_objectives": [f for f in record.get("flags", []) if "two objectives" in f],
        "flags": record.get("flags", []), "cost_usd": round(cost, 3), "seconds": round(time.time() - t0),
    }
    (folder / "summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False))
    (folder / "report.md").write_text(lecture_report(inp, summary, after, record))
    return summary


def lecture_report(inp: dict, s: dict, after: list[dict], record: dict) -> str:
    out = [f"# {inp['course_name']}: {inp['lecture_title']}", "",
           f"{s['slides']} slides ({s['content_slides']} content). Units: before {s['before']}, new extraction "
           f"{s['candidates']}, after the plan {s['after']}. Plan applied: {s['applied']}. Slides accounted for: "
           f"{s['coverage']}%. Cost ${s['cost_usd']}, {s['seconds']} s.", "", "## Units after the plan", ""]
    for i, k in enumerate(after, 1):
        slides = ", ".join(map(str, slides_of(k)))
        out.append(f"{i}. **{k['title']}** ({k.get('unit_type') or '?'}, {k.get('kind') or '?'}; slides {slides}) `{k['id']}`")
        out.append(f"   - Objective: {k.get('objective') or '(none)'}")
        if k.get("covers"):
            out.append(f"   - Covers: {'; '.join(k['covers'])}")
        if k.get("supporting"):
            out.append(f"   - Recalls: {', '.join(k['supporting'])}")
        if k.get("excludes"):
            out.append(f"   - Leaves out: {'; '.join(e['what'] + ' (' + e['unit'] + ')' for e in k['excludes'])}")
        if k.get("prerequisites"):
            out.append(f"   - Prerequisites: {', '.join(k['prerequisites'])}")
        if k.get("correction"):
            out.append(f"   - Correction of the slides: {k['correction']}")
    out += ["", "## Units before (old extraction)", ""]
    out += [f"- {k['title']} (slides {', '.join(map(str, slides_of(k)))}) `{k['id']}`" for k in inp["before_kus"]]
    if record.get("merges"):
        out += ["", "## Merges", ""] + [f"- `{m['unit']}` <- {', '.join(m['from'])}" for m in record["merges"]]
    if record.get("dropped"):
        out += ["", "## Candidates dropped", ""] + [f"- `{d['candidate']}`: {d['reason']}" for d in record["dropped"]]
    if record.get("left_out"):
        out += ["", "## Slides left out", ""] + [f"- {d['slide']}: {d['reason']}" for d in record["left_out"]]
    if record.get("outcomes"):
        out += ["", "## Syllabus outcomes", ""] + [
            f"- {o['text']} -> {', '.join(o['units']) or 'UNCOVERED: ' + o['uncovered']}" for o in record["outcomes"]]
    if record.get("essentials"):
        out += ["", "## Essentials", ""] + [f"- {e['what']} ({e['unit_type']}) -> `{e['unit']}`" for e in record["essentials"]]
    out += ["", "## Flags", ""] + ([f"- {f}" for f in s["flags"]] or ["(none)"])
    out += ["", f"Same-slide pairs before: {s['same_slides_before'] or 'none'}; after: {s['same_slides_after'] or 'none'}"]
    return "\n".join(out) + "\n"


def main() -> None:
    root = Path(sys.argv[1])
    names = sys.argv[2:] or sorted(p.name for p in root.iterdir() if (p / "input.json").exists())
    for name in names:
        print(f"[lecture_plan_compare] {name}", flush=True)
        s = run(root / name)
        print(f"  before {s['before']}, candidates {s['candidates']}, after {s['after']}, applied {s['applied']}, "
              f"${s['cost_usd']}, {s['seconds']} s", flush=True)
    rows = [json.loads((root / n / "summary.json").read_text()) for n in sorted(p.name for p in root.iterdir())
            if (root / n / "summary.json").exists()]
    lines = ["| Lecture | Slides (content) | Before | New extraction | After plan | Per content slide | Accounted for | "
             "Same-slide pairs before -> after | Two objectives? | Flags | Cost |", "|" + "---|" * 11]
    for s in rows:
        per = s["after"] / s["content_slides"] if s["content_slides"] else 0
        lines.append(f"| {s['name']}: {s['lecture']} | {s['slides']} ({s['content_slides']}) | {s['before']} | {s['candidates']} | "
                     f"{s['after']} | {per:.2f} | {s['coverage']}% | {len(s['same_slides_before'])} -> "
                     f"{len(s['same_slides_after'])} | {len(s['two_objectives'])} | {len(s['flags'])} | ${s['cost_usd']} |")
    (root / "report.md").write_text("# Lecture plan: before and after\n\n" + "\n".join(lines) + "\n\nPer lecture: "
                                    + ", ".join(f"{s['name']}/report.md" for s in rows) + "\n")
    print((root / "report.md").read_text())


if __name__ == "__main__":
    main()
