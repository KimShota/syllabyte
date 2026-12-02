"""
Writes the one-line teasers (deck_kus.write_teasers) for KUs of decks processed before teasers existed (2026-12), so
the lecture page has them while a check's questions are written. One model call per deck.

    python scripts/backfill_teasers.py --db apps/server/data/<stack>/syllabyte.db            # prints, writes nothing
    python scripts/backfill_teasers.py --db apps/server/data/<stack>/syllabyte.db --write    # stores them

Only KUs without a teaser are sent. --write changes decks.result_json in place: back the database up first, and
restart the server afterwards if it keeps the course in memory.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys

from curriculum_alignment_agent.deck_kus import EarlierKu, write_teasers


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True)
    ap.add_argument("--write", action="store_true", help="store the teasers (default: only print them)")
    ap.add_argument("--deck", help="only this deck id")
    args = ap.parse_args()

    uri = f"file:{args.db}" + ("" if args.write else "?mode=ro")
    db = sqlite3.connect(uri, uri=True)
    rows = db.execute(
        "SELECT d.id, d.file_name, l.n, d.result_json FROM decks d LEFT JOIN lectures l ON l.id = d.lecture_id "
        "WHERE d.status = 'ready' AND d.result_json IS NOT NULL" + (" AND d.id = ?" if args.deck else ""),
        (args.deck,) if args.deck else (),
    ).fetchall()
    for deck_id, file_name, lecture_n, result_json in rows:
        result = json.loads(result_json)
        todo = [k for k in result.get("kus", []) if not k.get("teaser")]
        if not todo:
            continue
        print(f"\n== {file_name} (lecture {lecture_n}, deck {deck_id}): {len(todo)} KUs", flush=True)
        got = write_teasers([EarlierKu(id=k["id"], title=k["title"], summary=k["summary"], lecture_n=lecture_n or 0) for k in todo])
        for k in todo:
            print(f"- {k['title']}\n    {got.get(k['id'], '(left out: the page shows the title alone)')}")
            if k["id"] in got:
                k["teaser"] = got[k["id"]]
        if args.write and got:
            db.execute("UPDATE decks SET result_json = ? WHERE id = ?", (json.dumps(result), deck_id))
            db.commit()
            print(f"   stored {len(got)}", flush=True)
    if not args.write:
        print("\n(dry run: nothing stored; add --write to store them)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
