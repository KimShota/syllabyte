"""scripts/engagement_metrics.py on a small made-up database: the study rule, pauses, speed, repeated failure, filters."""

from __future__ import annotations

import csv
import importlib.util
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("engagement_metrics", REPO / "scripts/engagement_metrics.py")
em = importlib.util.module_from_spec(_spec)
sys.modules["engagement_metrics"] = em  # dataclasses look their module up
_spec.loader.exec_module(em)

COURSE = "c1"
DAY1 = datetime(2027, 1, 10, 6, 0, tzinfo=timezone.utc)  # 10:00 in Dubai


def ms(day: int, minutes: float = 0) -> int:
    return int((DAY1 + timedelta(days=day - 1, minutes=minutes)).timestamp() * 1000)


def iso(day: int, minutes: float = 0) -> str:
    return (DAY1 + timedelta(days=day - 1, minutes=minutes)).isoformat().replace("+00:00", "Z")


def video(vid: str, ku: str) -> tuple:
    v = {"id": vid, "ku_id": ku, "title": vid, "duration_s": 100.0}
    items = [{"id": f"cp-{vid}", "ku_id": ku}, {"id": f"ns-{vid}", "ku_id": ku}]
    return (COURSE, ku, 1, json.dumps(v), json.dumps(items), "[]", 0, "balanced", "casual")


def visit(vid: str, day: int, minute: float, seconds: float, rate: float = 1.0) -> dict:
    return {"videoId": vid, "firstAt": ms(day, minute), "receivedAt": ms(day, minute + 2),
            "snapshot": {"sequence": 5, "intervals": [[0, seconds]], "elapsed_s": seconds / rate, "exposure_s": seconds,
                         "elapsed_by_rate": {str(rate): seconds / rate}, "position_s": seconds, "duration_s": 100.0,
                         "source": "video"}}


def session(sid: str, day: int, visits: dict, completed: list[str]) -> dict:
    return {"id": sid, "courseId": COURSE, "startedAt": ms(day), "updatedAt": ms(day, 10), "playback": visits,
            "completedVideos": completed, "checkIns": [], "away": [{"at": ms(day, 5), "seconds": 60}],
            "prompts": [], "endedAt": ms(day, 10), "endReason": "left"}


def answer(rid: str, item: str, context: str, vid: str | None, correct: bool, day: int, minute: float, latency_ms: int = 8000) -> dict:
    return {"id": rid, "item_id": item, "topic_id": "lecture-1", "video_id": vid, "context": context, "choice": 1,
            "correct": correct, "confidence": "pretty", "hint_used": False, "latency_ms": latency_ms, "at": ms(day, minute)}


def event(verb: str, day: int, minute: float, obj_id: str = "v1", **result) -> dict:
    return {"id": f"ev-{verb}-{day}-{minute}", "verb": verb, "object": {"type": "video", "id": obj_id}, "result": result,
            "context": {"screen": "/watch", "course_id": COURSE}, "timestamp": iso(day, minute)}


def make_db(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript("""
      CREATE TABLE users (id TEXT PRIMARY KEY, email TEXT, participant_code TEXT, self_registered INTEGER, created_at INTEGER);
      CREATE TABLE allowlist (email TEXT, role TEXT, added_at INTEGER);
      CREATE TABLE user_profile (user_id TEXT PRIMARY KEY, json TEXT, updated_at INTEGER);
      CREATE TABLE course_state (user_id TEXT, course_id TEXT, json TEXT, updated_at INTEGER);
      CREATE TABLE videos (course_id TEXT, ku_id TEXT, level INTEGER, video_json TEXT, items_json TEXT, flags_json TEXT,
                           made_at INTEGER, emphasis TEXT, tone TEXT);
      CREATE TABLE questions (id TEXT PRIMARY KEY, course_id TEXT, deck_id TEXT, ku_id TEXT, tier TEXT, item_json TEXT,
                              flags_json TEXT, created_at INTEGER);
    """)
    con.executemany("INSERT INTO videos VALUES (?,?,?,?,?,?,?,?,?)", [video("v1", "ku1"), video("v2", "ku2"), video("v3", "ku3")])
    con.execute("INSERT INTO questions VALUES ('as-ku1-basic', 'c1', 'd1', 'ku1', 'basic', '{}', '[]', 0)")
    users = [("u1", "p1@x", "S-ONE", "research"), ("u2", "p2@x", "S-TWO", "no_research"), ("u3", "r@x", "S-RES", "research")]
    for uid, email, code, consent in users:
        con.execute("INSERT INTO users VALUES (?,?,?,0,0)", (uid, email, code))
        con.execute("INSERT INTO allowlist VALUES (?,?,0)", (email, "researcher" if uid == "u3" else "student"))
    events = [
        event("video_pause", 1, 1, t=10, cause="tap", speed=1),
        event("pause_ended", 1, 1.1, **{"from": 10, "t": 10, "paused_s": 4, "how": "resumed", "cause": "tap"}),
        event("video_pause", 1, 2, t=20, cause="tap", speed=1),
        event("pause_ended", 1, 2.1, **{"from": 20, "t": 20, "paused_s": 2, "how": "left", "cause": "tap"}),
        event("video_pause", 1, 3, t=20, cause="still_paused", speed=1),
        event("pause_ended", 1, 3.1, **{"from": 20, "t": 20, "paused_s": 3, "how": "resumed", "cause": "still_paused"}),
        event("speed_changed", 1, 4, **{"from": 1, "to": 1.5, "t": 30, "via": "player"}),
        event("video_seek", 1, 5, **{"from": 50, "to": 40, "via": "double_tap"}),
        event("terms_opened", 3, 1, t=5, playing=True, count=4),
    ]
    con.execute("INSERT INTO user_profile VALUES ('u1', ?, 0)", (json.dumps(
        {"participant_code": "S-ONE", "consent": "research", "condition": "A", "clock_offset_ms": 0, "events": events}),))
    for uid in ("u2", "u3"):
        con.execute("INSERT INTO user_profile VALUES (?, ?, 0)", (uid, json.dumps(
            {"participant_code": f"S-{uid}", "consent": "research" if uid == "u3" else "no_research", "events": [event("video_seek", 1, 1)]})))
    state = {
        "learning_sessions": {
            "s1": session("s1", 1, {"pa": visit("v1", 1, 0, 95), "pb": visit("v2", 1, 3, 96, rate=1.5), "pc": visit("v3", 1, 6, 5)}, ["v1", "v2"]),
            "s2": session("s2", 3, {"pd": visit("v3", 3, 0, 98)}, ["v3"]),
        },
        "responses": [
            answer("r1", "cp-v1", "checkpoint", "v1", False, 1, 2),
            answer("r2", "cp-v2", "checkpoint", "v2", True, 1, 5, latency_ms=1000),
            answer("r3", "ns-v1", "next_session", "v1", False, 3, 1),
            answer("r4", "as-ku1-basic", "assessment", None, False, 3, 2),
            answer("r5", "cp-v3", "checkpoint", "v3", True, 3, 3),
            answer("r0", "as-ku1-basic", "assessment", None, True, 1, -30),  # a pre-check before the video: not practice
        ],
    }
    con.execute("INSERT INTO course_state VALUES ('u1', 'c1', ?, 0)", (json.dumps(state),))
    con.commit()
    con.close()


def rows(path: Path) -> list[dict]:
    with path.open() as f:
        return list(csv.DictReader(f))


def test_engagement_metrics(tmp_path):
    db = tmp_path / "s.db"
    make_db(db)
    out = tmp_path / "out"
    assert em.main(["--db", str(db), "--out", str(out)]) == 0

    people = rows(out / "participants.csv")
    assert [p["participant"] for p in people] == ["S-ONE"]  # no consent and researcher accounts left out
    p = people[0]
    # day 1 qualifies (2 videos completed, 2 in-video answers); day 3 has one of each; day 2 nothing
    assert p["daily_status"] == "Q.W..........."
    assert p["qualifying_days"] == "1" and p["active_days"] == "2" and p["met_study_rule"] == "0"
    assert float(p["gap_days_mean"]) == 2 and p["longest_break_days"] == "1"
    assert p["videos_completed"] == "3" and p["early_leaves"] == "1" and p["glances"] == "1"
    # pauses: the one left and come back to counts once, its two parts added up
    assert p["pauses"] == "2" and float(p["pause_s_total"]) == 9 and float(p["pause_s_median"]) == 4.5
    assert p["speed_changes"] == "1" and p["speed_last_chosen"] == "1.5" and p["seeks_back"] == "1"
    # time: v2 played 96 s of video in 64 s at 1.5x
    assert float(p["share_time_above_1x"]) == round(64 / (95 + 64 + 5 + 98), 3)
    assert p["quiz_answers_in_video"] == "3" and p["rapid_answers_fixed"] == "1"
    # ku1 after its video: wrong (checkpoint), wrong (next day), wrong (review) -> repeated failure; the pre-check before
    # the video does not count
    ku = {r["ku_id"]: r for r in rows(out / "ku_practice.csv")}
    assert ku["ku1"]["answers_after_video"] == "3" and ku["ku1"]["repeated_failure"] == "1"
    assert ku["ku2"]["repeated_failure"] == "0"
    assert p["kus_repeated_failure"] == "1"

    pauses = rows(out / "pauses.csv")
    assert [(float(x["paused_s"]), x["came_back"]) for x in pauses] == [(4, "0"), (5, "1")]
    days = rows(out / "days.csv")
    assert [d["qualifying_day"] for d in days[:3]] == ["1", "0", "0"] and days[0]["date"] == "2027-01-10"
    feat = rows(out / "feature_use.csv")[0]
    assert feat["n_terms_opened"] == "1" and feat["n_video_pause"] == "3"
    assert "Boroujeni" in (out / "codebook.md").read_text()


def test_start_dates_move_day_one(tmp_path):
    db = tmp_path / "s.db"
    make_db(db)
    starts = tmp_path / "starts.csv"
    starts.write_text("participant_code,start_date\nS-ONE,2027-01-09\n")
    out = tmp_path / "out"
    em.main(["--db", str(db), "--out", str(out), "--start-dates", str(starts)])
    assert rows(out / "participants.csv")[0]["daily_status"].startswith(".Q.W")
