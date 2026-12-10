"""
Step 5 of plan/lecture-objectives-plan.md: one lecture's videos, made as the worker makes them (run_video_job), then
checked for overlap between videos and for each keeping to its objective. API calls: about $0.17 a video, plus a
critique each (the live job skips it).

Reads a scripts/lecture_plan_compare.py folder (input.json, after.json) and writes <folder>/videos-L<level>/: one
folder per unit, overlap.json, critiques.json, report.md and index.html (the videos side by side).

    .venv/bin/python scripts/lecture_videos.py runs/lecture-plan/prob-ch9 [--level 2] [--workers 3] [--only ku-a ku-b]
        [--tone academic] [--emphasis intuition|formal] [--tag=-academic]
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path

from curriculum_alignment_agent.deck_kus import UploadKU
from ingestion_agent.uploads import read_deck
from ingestion_agent.video_job import run_video_job
from script_generation_agent.critic import critique_storyboard
from syllabyte_common.models import CourseCorpus, RunManifest, Script


def narration(script: dict) -> str:
    out = []
    for seg in script.get("segments", []):
        if "narration" in seg:
            out.append(seg["narration"])
        out += [b.get("narration", "") for b in seg.get("beats", [])]
    return " ".join(out)


def grams(text: str, n: int = 4) -> set[tuple[str, ...]]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {tuple(words[i:i + n]) for i in range(len(words) - n + 1)}


def draws(script: dict) -> set[str]:
    """The picture calls a video makes, normalised: two videos drawing the same thing share them."""
    out = set()
    for seg in script.get("segments", []):
        for beat in seg.get("beats", []):
            for call in beat.get("draw", []) or []:
                out.add(re.sub(r"\s+", "", call))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--level", type=int, default=2)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--tag", default="", help="appended to the output folder's name, e.g. -v2")
    ap.add_argument("--tone", default="casual", choices=["casual", "academic"], help="how the characters talk")
    ap.add_argument("--emphasis", default="balanced", choices=["intuition", "balanced", "formal"],
                    help="the student's explanation emphasis")
    args = ap.parse_args()

    inp = json.loads((args.folder / "input.json").read_text())
    units = [UploadKU.model_validate(k) for k in json.loads((args.folder / "after.json").read_text())]
    if args.only:
        units = [u for u in units if u.id in args.only]
    out = args.folder / f"videos-L{args.level}{args.tag}"
    out.mkdir(exist_ok=True)
    _, deck = read_deck(args.folder / inp["pdf"], args.folder / "work", args.folder.name)
    corpus = CourseCorpus(course_name=inp["course_name"], syllabus_path="", syllabus_text=inp["syllabus_text"], decks=[deck])
    by_id = {u.id: u for u in units}
    all_by_id = {k["id"]: k for k in json.loads((args.folder / "after.json").read_text())}

    def make(u: UploadKU) -> dict:
        done = out / u.id / "result.json"
        if done.exists():
            return json.loads(done.read_text())
        d = out / u.id
        d.mkdir(exist_ok=True)
        prereqs = [{"id": p, "title": all_by_id[p]["title"], "short_title": all_by_id[p]["short_title"]}
                   for p in u.prerequisites if p in all_by_id]
        payload = {
            "deck_id": args.folder.name, "ku": u.model_dump(mode="json"), "level": args.level, "emphasis": args.emphasis,
            "tone": args.tone,
            "lecture_n": inp["lecture_n"], "topic_id": args.folder.name, "short_title": u.short_title,
            "course_name": inp["course_name"], "syllabus_text": inp["syllabus_text"], "prereqs": prereqs,
        }
        manifest = RunManifest(run_id=f"step5-{u.id}")
        t0 = time.time()
        try:
            res = run_video_job(payload, deck, out / "work", lambda name, f: shutil.copy(f, d / name),
                                manifest=manifest, log=lambda m: print(f"  {m}", flush=True), dir_name=u.id)
        except Exception as e:  # one failed video should not stop the others
            print(f"[lecture_videos] {u.id} failed: {type(e).__name__}: {e}", flush=True)
            return {"id": u.id, "failed": f"{type(e).__name__}: {e}"}
        shutil.copy(out / "work" / u.id / "script.json", d / "script.json")
        r = {"id": u.id, "cost_usd": res["cost_usd"], "seconds": round(time.time() - t0),
             "duration": res["video"].get("duration_s") or res["video"].get("duration")}
        done.write_text(json.dumps(r, indent=1))
        return r

    print(f"[lecture_videos] {len(units)} videos at L{args.level}, {args.workers} at a time", flush=True)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(make, units))

    made = [r for r in results if "failed" not in r]
    scripts = {r["id"]: json.loads((out / r["id"] / "script.json").read_text()) for r in made}

    critiques = {}
    crit_path = out / "critiques.json"
    if crit_path.exists():
        critiques = json.loads(crit_path.read_text())
    for kid, script in scripts.items():
        if kid in critiques:
            continue
        m = RunManifest(run_id=f"step5-critic-{kid}")
        try:
            res = critique_storyboard(Script.model_validate(script), corpus, by_id[kid], level=args.level, manifest=m,
                                      tone=args.tone, emphasis=args.emphasis)
            score = res.rounds[0]
            critiques[kid] = {"scores": score.model_dump(exclude={"issues"}), "issues": score.issues,
                              "scope": [i for i in score.issues if i.lower().startswith("scope")]}
        except Exception as e:  # noqa: BLE001
            critiques[kid] = {"error": f"{type(e).__name__}: {e}"}
        crit_path.write_text(json.dumps(critiques, indent=1, ensure_ascii=False))

    g = {k: grams(narration(s)) for k, s in scripts.items()}
    dr = {k: draws(s) for k, s in scripts.items()}
    pairs = []
    for a, b in combinations(scripts, 2):
        shared = g[a] & g[b]
        share = len(shared) / max(1, min(len(g[a]), len(g[b])))
        pic = len(dr[a] & dr[b])
        pairs.append({"a": a, "b": b, "shared_4grams": len(shared), "share": round(share, 3), "shared_draws": pic,
                      "examples": [" ".join(x) for x in sorted(shared)[:8]]})
    pairs.sort(key=lambda p: -p["share"])
    (out / "overlap.json").write_text(json.dumps(pairs, indent=1, ensure_ascii=False))

    lines = [f"# {inp['course_name']}: {inp['lecture_title']}, videos at Level {args.level}", "",
             f"{len(made)} of {len(units)} made; cost ${sum(r['cost_usd'] for r in made):.2f} for the videos.", "",
             "## Pairs sharing narration (4-word phrases shared, as a share of the shorter video's)", ""]
    over = [p for p in pairs if p["share"] > 0.10]
    lines += [f"- {p['a']} / {p['b']}: {p['share']:.0%} ({p['shared_4grams']}), e.g. \"{p['examples'][0]}\"" for p in over] \
        or ["(no pair over 10%)"]
    top = pairs[:3]
    lines += ["", "Highest three: " + "; ".join(f"{p['a']} / {p['b']} {p['share']:.0%}" for p in top)]
    lines += ["", "## Keeping to the objective (critic's scope issues)", ""]
    for kid in scripts:
        c = critiques.get(kid, {})
        lines.append(f"- `{kid}`: " + ("; ".join(c.get("scope", [])) or ("error: " + c["error"] if "error" in c else "no scope issue")))
    failed = [r for r in results if "failed" in r]
    if failed:
        lines += ["", "## Failed", ""] + [f"- {r['id']}: {r['failed']}" for r in failed]
    (out / "report.md").write_text("\n".join(lines) + "\n")

    cards = []
    for u in units:
        if u.id not in scripts:
            continue
        c = critiques.get(u.id, {})
        scope = "".join(f"<li>{html.escape(s)}</li>" for s in c.get("scope", [])) or "<li>no scope issue</li>"
        excl = "; ".join(e.what for e in u.excludes)
        cards.append(f"""<div class="card"><h3>{html.escape(u.title)}</h3>
<video controls preload="metadata" src="{u.id}/video.mp4" poster="{u.id}/poster.jpg"></video>
<p><b>Objective:</b> {html.escape(u.objective)}</p><p><b>Covers:</b> {html.escape('; '.join(u.covers))}</p>
{f'<p><b>Leaves out:</b> {html.escape(excl)}</p>' if excl else ''}<p><b>Critic, scope:</b></p><ul>{scope}</ul></div>""")
    (out / "index.html").write_text(f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{html.escape(inp['lecture_title'])} L{args.level}</title>
<style>body{{font-family:system-ui;margin:24px}}.grid{{display:flex;flex-wrap:wrap;gap:20px}}.card{{width:330px}}
video{{width:320px;border-radius:8px;background:#000}}h3{{font-size:15px}}p,li{{font-size:13px}}</style></head>
<body><h1>{html.escape(inp['lecture_title'])}: videos at Level {args.level}</h1><div class="grid">{''.join(cards)}</div></body></html>""")
    print((out / "report.md").read_text())


if __name__ == "__main__":
    main()
