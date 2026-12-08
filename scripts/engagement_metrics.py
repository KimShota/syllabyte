#!/usr/bin/env python
"""
Behavioral engagement metrics for the user study (RQ3), from a copy of the server's database.

    uv run python scripts/engagement_metrics.py --db path/to/syllabyte.db --out runs/engagement
    uv run python scripts/engagement_metrics.py --db a.db --db b.db --start-dates starts.csv --days 14

Reads only (the database is opened read-only). Writes CSV tables and a codebook to --out:

    participants.csv   one row per participant: every summary metric (the table for the paper)
    days.csv           one row per participant and study day: activity, videos, quizzes, qualifying day
    sessions.csv       one row per learning session (a stretch in the video feed; ends after 10 min idle)
    video_visits.csv   one row per time a video was on screen: share watched, where it was left, rewatch, speed
    pauses.csv         one row per pause, with its length
    quiz_answers.csv   one row per answer: correctness, confidence, response time, rapid-guess flags
    ku_practice.csv    one row per participant and knowledge unit: answers after its video, repeated failure
    feature_use.csv    one row per participant: how often each logged action was used
    events.csv         the raw event log, flattened (one row per event)
    codebook.md        what every column means, how it is computed, and the paper it follows

Two places hold the data, and both are read: the event log (each student's profile: taps, seeks, pauses, speed
changes, terms opened, skips) and each student's course state (learning sessions with their playback records, and
every answer). Only students who consented to research are included, never researcher accounts, and only real video
playback counts (not the stand-in clock of a video without its file) unless asked otherwise.

"Day 1" is a participant's first day with any activity, in --tz (default Asia/Dubai), unless --start-dates gives it:
a CSV with columns participant_code,start_date (YYYY-MM-DD), e.g. their onboarding day.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sqlite3
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

# The app's own rules, so the analysis counts what the app counted (packages/core).
WATCHED_COVERAGE = 0.9  # api/learning.ts: a video counts as watched at 90% unique coverage
EARLY_COVERAGE = 0.5  # logic/engagementDrift.ts: moved on before half of it played
GLANCE_S = 10.0  # api/learning.ts: under 10 s of unique playback is only a glance (swiped past)
PRACTICE_CONTEXTS = {"checkpoint", "next_session", "prove_it", "retention", "assessment"}


# ---------------------------------------------------------------- loading


@dataclass
class Participant:
    user_id: str
    code: str
    condition: str | None
    consent: str | None
    clock_offset_ms: int
    events: list[dict] = field(default_factory=list)
    courses: dict[str, dict] = field(default_factory=dict)  # course_id -> course state
    start: date | None = None


def _ro(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def _tables(con: sqlite3.Connection) -> set[str]:
    return {r[0] for r in con.execute("select name from sqlite_master where type = 'table'")}


def load(dbs: list[Path], include_all: bool, exclude: set[str]) -> tuple[list[Participant], dict, dict]:
    """Participants, plus video info by (course, video id) and the KU of every item by item id."""
    people: list[Participant] = []
    videos: dict[tuple[str, str], dict] = {}
    item_ku: dict[str, str] = {}
    for db in dbs:
        con = _ro(db)
        tables = _tables(con)
        roles = {}
        if "allowlist" in tables:
            roles = {r["email"]: r["role"] for r in con.execute("select email, role from allowlist")}
        offsets = {}
        if "study_clock" in tables:
            offsets = {r["user_id"]: r["offset_ms"] for r in con.execute("select user_id, offset_ms from study_clock")}
        for r in con.execute("select course_id, ku_id, level, video_json, items_json from videos"):
            v = json.loads(r["video_json"])
            info = {"ku_id": r["ku_id"], "title": v.get("title", ""), "duration_s": v.get("duration_s"), "level": r["level"]}
            videos[(r["course_id"], v.get("id", r["ku_id"]))] = info
            for it in json.loads(r["items_json"] or "[]"):
                if isinstance(it, dict) and it.get("id"):
                    item_ku[it["id"]] = it.get("ku_id") or r["ku_id"]
        if "questions" in tables:
            for r in con.execute("select id, ku_id from questions"):
                item_ku[r["id"]] = r["ku_id"]
        profiles = {r["user_id"]: json.loads(r["json"]) for r in con.execute("select user_id, json from user_profile")}
        states: dict[str, dict[str, dict]] = defaultdict(dict)
        for r in con.execute("select user_id, course_id, json from course_state"):
            states[r["user_id"]][r["course_id"]] = json.loads(r["json"])
        for u in con.execute("select id, email, participant_code from users"):
            prof = profiles.get(u["id"], {})
            if roles.get(u["email"]) == "researcher":
                continue
            if not include_all and prof.get("consent") != "research":
                continue
            code = prof.get("participant_code") or u["participant_code"]
            if code in exclude:
                continue
            people.append(Participant(
                user_id=u["id"], code=code, condition=prof.get("condition"), consent=prof.get("consent"),
                clock_offset_ms=int(offsets.get(u["id"], 0) or prof.get("clock_offset_ms", 0) or 0),
                events=prof.get("events", []), courses={c: s for c, s in states[u["id"]].items()},
            ))
        con.close()
    return people, videos, item_ku


# ---------------------------------------------------------------- time


class Clock:
    def __init__(self, tz: str):
        self.tz = ZoneInfo(tz)

    def ms(self, ms: float) -> datetime:
        return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).astimezone(self.tz)

    def iso(self, s: str) -> datetime:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(self.tz)

    @staticmethod
    def day(d: datetime, start: date) -> int:
        return (d.date() - start).days + 1


def fmt(d: datetime | None) -> str:
    return d.isoformat(timespec="seconds") if d else ""


def r2(x: float | None, n: int = 2):
    return "" if x is None else round(x, n)


def covered(intervals: list[list[float]]) -> float:
    total, end = 0.0, -math.inf
    for a, b in sorted(intervals):
        if a > end:
            total += b - a
            end = b
        elif b > end:
            total += b - end
            end = b
    return total


# ---------------------------------------------------------------- per-participant tables


def build(people: list[Participant], videos: dict, item_ku: dict, clock: Clock, args) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = defaultdict(list)
    all_answers: list[dict] = []

    for p in people:
        acts: list[datetime] = []  # every moment of activity, for day 1 and active days
        ev = sorted(p.events, key=lambda e: e.get("timestamp", ""))
        for e in ev:
            acts.append(clock.iso(e["timestamp"]))
        sessions, visits, answers = [], [], []
        for course_id, st in p.courses.items():
            for sid, s in (st.get("learning_sessions") or {}).items():
                sessions.append((course_id, s))
                acts.append(clock.ms(s["startedAt"]))
                for pid, row in s.get("playback", {}).items():
                    visits.append((course_id, s, pid, row))
            for r in st.get("responses", []):
                answers.append((course_id, r))
                acts.append(clock.ms(r["at"]))
        if p.start is None:
            p.start = min(acts).date() if acts else None
        if p.start is None:
            continue
        day = lambda d: Clock.day(d, p.start)  # noqa: E731

        # -- video visits (playback records): metrics 4, 5, 6 (rewatch), 7 (speed)
        first_visit: dict[tuple[str, str], datetime] = {}
        vrows = []
        for course_id, s, pid, row in visits:
            snap = row["snapshot"]
            if snap.get("source") != "video" and not args.include_demo:
                continue
            vid = row["videoId"]
            info = videos.get((course_id, vid), {})
            dur = snap.get("duration_s") or info.get("duration_s") or 0
            unique = covered(snap.get("intervals", []))
            cov = unique / dur if dur else 0.0
            done = vid in s.get("completedVideos", [])
            at = clock.ms(row.get("firstAt") or row.get("receivedAt") or s["startedAt"])
            last = clock.ms(row.get("receivedAt") or s["updatedAt"])
            key = (course_id, vid)
            first_visit[key] = min(first_visit.get(key, at), at)
            elapsed, exposure = snap.get("elapsed_s", 0.0), snap.get("exposure_s", 0.0)
            by_rate = snap.get("elapsed_by_rate")
            vrows.append({
                "participant": p.code, "course_id": course_id, "session_id": s["id"], "playback_id": pid,
                "video_id": vid, "ku_id": info.get("ku_id", vid), "level": info.get("level", ""), "source": snap.get("source"),
                "started": fmt(at), "last_saved": fmt(last), "study_day": day(at),
                "duration_s": r2(dur, 1), "unique_s": r2(unique, 1), "coverage": r2(cov, 3),
                "completed_in_session": int(done), "early_leave": int(not done and cov < EARLY_COVERAGE),
                "glance": int(not done and unique < GLANCE_S),
                "leave_position_s": r2(snap.get("position_s"), 1),
                "leave_share": r2((snap.get("position_s") or 0) / dur if dur else None, 3),
                "playing_s": r2(elapsed, 1), "content_played_s": r2(exposure, 1),
                "rewatch_s": r2(max(0.0, exposure - unique), 1),
                "mean_speed": r2(exposure / elapsed if elapsed > 0 else None, 3),
                "seconds_by_speed": json.dumps({k: round(v, 1) for k, v in by_rate.items()}) if by_rate else "",
                "_by_rate": by_rate or {}, "_elapsed": elapsed, "_exposure": exposure, "_at": at, "_last": last,
                "_done": done, "_unique": unique,
            })
        out["video_visits"] += vrows

        # completions: a video completed in a session counts on the day its last playback in that session was saved
        completions: list[tuple[int, str]] = []
        for course_id, s in sessions:
            for vid in s.get("completedVideos", []):
                rows = [v for v in vrows if v["session_id"] == s["id"] and v["video_id"] == vid]
                when = max((v["_last"] for v in rows), default=clock.ms(s["updatedAt"]))
                completions.append((day(when), vid))

        # -- sessions: metric 1
        srows = []
        for course_id, s in sessions:
            start, end = clock.ms(s["startedAt"]), clock.ms(s["updatedAt"])
            away = sum(a.get("seconds", 0) for a in s.get("away") or [])
            mine = [v for v in vrows if v["session_id"] == s["id"]]
            srows.append({
                "participant": p.code, "course_id": course_id, "session_id": s["id"], "started": fmt(start),
                "last_activity": fmt(end), "study_day": day(start),
                "minutes_in_feed": r2((s["updatedAt"] - s["startedAt"]) / 60000, 2),
                "away_minutes": r2(away / 60, 2), "playing_minutes": r2(sum(v["_elapsed"] for v in mine) / 60, 2),
                "videos_on_screen": len(mine), "videos_completed": len(s.get("completedVideos", [])),
                "drift_prompts": len(s.get("prompts") or []), "end_reason": s.get("endReason") or "open",
                "_start": start, "_min": (s["updatedAt"] - s["startedAt"]) / 60000,
            })
        out["sessions"] += srows

        # -- answers: metrics 8, 10, 11
        arows = []
        for course_id, r in answers:
            at = clock.ms(r["at"])
            ku = item_ku.get(r["item_id"]) or videos.get((course_id, r.get("video_id") or ""), {}).get("ku_id", "")
            fv = first_visit.get((course_id, r.get("video_id") or ""))
            if fv is None and ku:
                fv = min((t for (c, v), t in first_visit.items() if c == course_id and videos.get((c, v), {}).get("ku_id", v) == ku), default=None)
            arows.append({
                "participant": p.code, "course_id": course_id, "response_id": r["id"], "item_id": r["item_id"], "ku_id": ku,
                "context": r["context"], "video_id": r.get("video_id") or "", "answered": fmt(at), "study_day": day(at),
                "choice": r["choice"], "not_sure": int(r["choice"] == "not_sure"),
                "correct": "" if r.get("correct") is None else int(r["correct"]),
                "confidence": r.get("confidence") or "", "latency_s": r2(r["latency_ms"] / 1000, 2),
                "after_video": int(fv is not None and fv <= at),
                "_at": at, "_lat": r["latency_ms"] / 1000,
            })
        arows.sort(key=lambda a: a["_at"])
        all_answers += arows
        out["quiz_answers"] += arows

        # -- pauses (events): metric 6
        prows = []
        for e in ev:
            if e["verb"] != "pause_ended":
                continue
            res = e.get("result") or {}
            vid = (e.get("object") or {}).get("id", "")
            if res.get("cause") == "still_paused" and prows and prows[-1]["video_id"] == vid and prows[-1]["how"] == "left":
                prev = prows[-1]  # the same pause, after the student came back to the page
                prev["paused_s"] = r2(prev["paused_s"] + (res.get("paused_s") or 0), 1)
                prev["how"] = res.get("how", "")
                prev["came_back"] = 1
                continue
            ended = clock.iso(e["timestamp"])
            prows.append({
                "participant": p.code, "course_id": (e.get("context") or {}).get("course_id") or "", "video_id": vid,
                "ended": fmt(ended), "study_day": day(ended), "position_s": res.get("from", ""),
                "paused_s": r2(res.get("paused_s") or 0, 1), "cause": res.get("cause", ""), "how": res.get("how", ""),
                "came_back": 0,
            })
        out["pauses"] += prows

        # -- the event log, flat, and feature use: metrics 6, 7, 9, 12
        verbs = Counter(e["verb"] for e in ev)
        seeks = [e.get("result") or {} for e in ev if e["verb"] == "video_seek"]
        speeds = [e.get("result") or {} for e in ev if e["verb"] == "speed_changed"]
        for e in ev:
            t = clock.iso(e["timestamp"])
            out["events"].append({
                "participant": p.code, "course_id": (e.get("context") or {}).get("course_id") or "", "timestamp": fmt(t),
                "study_day": day(t), "verb": e["verb"], "object_type": (e.get("object") or {}).get("type", ""),
                "object_id": (e.get("object") or {}).get("id", ""), "result": json.dumps(e.get("result") or {}),
                "screen": (e.get("context") or {}).get("screen", ""),
            })
        prompt_answers = Counter()
        for _, s in sessions:
            for pr in s.get("prompts") or []:
                prompt_answers[pr.get("kind", "") + (":answered" if pr.get("answer") or pr.get("action") else ":unanswered")] += 1
        out["feature_use"].append({"participant": p.code, **{f"n_{v}": n for v, n in sorted(verbs.items())},
                                   **{f"prompt_{k}": n for k, n in sorted(prompt_answers.items())}})

        # -- days: metrics 1, 2, 3 and the study rule
        active_days = sorted({day(a) for a in acts})
        last_day = max([args.days] + active_days)
        drows = []
        for d in range(1, last_day + 1):
            ses = [s for s in srows if s["study_day"] == d]
            vis = [v for v in vrows if v["study_day"] == d]
            ans = [a for a in arows if a["study_day"] == d]
            # distinct videos and quiz questions: the same video completed twice in a day counts once
            comp = len({vid for cd, vid in completions if cd == d})
            cps = len({a["item_id"] for a in ans if a["context"] == "checkpoint"})
            qualifying = comp >= args.min_videos and cps >= args.min_quizzes
            active = d in active_days
            status = "Q" if qualifying else "W" if comp > 0 else "A" if active else "."
            drows.append({
                "participant": p.code, "study_day": d, "date": date.fromordinal(p.start.toordinal() + d - 1).isoformat(),
                "in_window": int(d <= args.days), "active": int(active), "sessions": len(ses),
                "minutes_in_feed": r2(sum(s["_min"] for s in ses), 1), "playing_minutes": r2(sum(v["_elapsed"] for v in vis) / 60, 1),
                "videos_completed": comp, "quiz_answers_in_video": cps, "all_answers": len(ans),
                "qualifying_day": int(qualifying), "status": status,
            })
        out["days"] += drows

        out["_people"].append({"p": p, "vrows": vrows, "srows": srows, "arows": arows, "prows": prows, "drows": drows,
                               "active_days": active_days, "verbs": verbs, "seeks": seeks, "speeds": speeds,
                               "completions": completions, "ev": ev})

    # -- rapid guessing needs every participant's answers (the NT10 threshold is per item): metric 10
    by_item = defaultdict(list)
    for a in all_answers:
        by_item[a["item_id"]].append(a["_lat"])
    for a in all_answers:
        lats = by_item[a["item_id"]]
        nt10 = min(args.nt10_cap, 0.1 * statistics.median(lats)) if len(lats) >= args.nt10_min else None
        a["nt10_threshold_s"] = r2(nt10, 2)
        a["rapid_fixed"] = int(a["_lat"] < args.rapid_s)
        a["rapid_nt10"] = "" if nt10 is None else int(a["_lat"] < nt10)

    # -- KU practice after the video: metric 11 (adapted wheel-spinning)
    for pp in out["_people"]:
        per_ku = defaultdict(list)
        for a in pp["arows"]:
            if a["ku_id"] and a["after_video"] and a["context"] in PRACTICE_CONTEXTS and a["correct"] != "":
                per_ku[(a["course_id"], a["ku_id"])].append(a["correct"])
        rows = []
        for (course_id, ku), seq in sorted(per_ku.items()):
            run = longest_wrong = streak = 0
            mastered = False
            for c in seq:
                run = 0 if c else run + 1
                longest_wrong = max(longest_wrong, run)
                streak = streak + 1 if c else 0
                mastered = mastered or streak >= args.mastery_streak
            rows.append({
                "participant": pp["p"].code, "course_id": course_id, "ku_id": ku, "answers_after_video": len(seq),
                "correct": sum(seq), "wrong": len(seq) - sum(seq), "longest_wrong_run": longest_wrong,
                "mastered": int(mastered), "repeated_failure": int(longest_wrong >= args.fail_run and not mastered),
                "last_answer_correct": seq[-1],
            })
        pp["kurows"] = rows
        out["ku_practice"] += rows

    # -- the participant summary
    for pp in out["_people"]:
        out["participants"].append(summary(pp, args))
    return out


def hour_concentration(vrows: list[dict], srows: list[dict]) -> tuple[float | None, int | None]:
    """1 - H/log2(24) of playing time by hour of day (0: spread evenly, 1: all in one hour), and the modal hour."""
    hours = Counter()
    for v in vrows:
        hours[v["_at"].hour] += v["_elapsed"]
    if sum(hours.values()) <= 0:
        for s in srows:
            hours[s["_start"].hour] += 1
    total = sum(hours.values())
    if total <= 0:
        return None, None
    h = -sum((n / total) * math.log2(n / total) for n in hours.values() if n > 0)
    return 1 - h / math.log2(24), max(hours, key=hours.get)


def summary(pp: dict, args) -> dict:
    p: Participant = pp["p"]
    vrows, srows, arows, prows, drows = pp["vrows"], pp["srows"], pp["arows"], pp["prows"], pp["drows"]
    window = [d for d in drows if d["in_window"]]
    active_days = [d for d in pp["active_days"] if 1 <= d]
    in_win = [d for d in active_days if d <= args.days]
    gaps = [b - a for a, b in zip(in_win, in_win[1:])]
    sess_min = [s["_min"] for s in srows]
    conc, modal = hour_concentration(vrows, srows)
    play_s = sum(v["_elapsed"] for v in vrows)
    exposure = sum(v["_exposure"] for v in vrows)
    by_rate = Counter()
    for v in vrows:
        for k, s in v["_by_rate"].items():
            by_rate[k] += s
    rate_total = sum(by_rate.values())
    qual = [d for d in window if d["qualifying_day"]]
    half = args.days // 2
    cps = [a for a in arows if a["context"] == "checkpoint"]
    skips_cp = pp["verbs"].get("checkpoint_skipped", 0)
    graded = [a for a in cps if a["correct"] != ""]
    rapid_nt = [a for a in arows if a["rapid_nt10"] != ""]
    per_video = defaultdict(float)
    for v in vrows:
        per_video[v["video_id"]] = max(per_video[v["video_id"]], v["coverage"] or 0)
    comp_by_day = Counter(d for d, _ in set(pp["completions"]))
    back = [s for s in pp["seeks"] if (s.get("to") or 0) < (s.get("from") or 0)]
    return {
        "participant": p.code, "condition": p.condition or "", "day1": p.start.isoformat(),
        # 1 sessions and time
        "active_days": len(in_win), "active_days_after_window": len([d for d in active_days if d > args.days]),
        "sessions": len(srows), "sessions_per_active_day": r2(len(srows) / len(in_win) if in_win else None),
        "session_min_mean": r2(statistics.mean(sess_min) if sess_min else None),
        "session_min_median": r2(statistics.median(sess_min) if sess_min else None),
        "feed_minutes_total": r2(sum(sess_min), 1), "playing_minutes_total": r2(play_s / 60, 1),
        "away_minutes_total": r2(sum(s["away_minutes"] or 0 for s in srows), 1),
        # 2 regularity
        "gap_days_mean": r2(statistics.mean(gaps) if gaps else None),
        "gap_days_sd": r2(statistics.stdev(gaps) if len(gaps) > 1 else None),
        "longest_break_days": max(gaps) - 1 if gaps else "",
        "hour_concentration": r2(conc, 3), "modal_hour": "" if modal is None else modal,
        # 3 pattern over time and the study rule
        "daily_status": "".join(d["status"] for d in window),
        "qualifying_days": len(qual),
        "qualifying_days_first_half": len([d for d in qual if d["study_day"] <= half]),
        "qualifying_days_second_half": len([d for d in qual if d["study_day"] > half]),
        "met_study_rule": int(len(qual) >= args.required_days),
        "last_active_day": max(active_days) if active_days else "",
        "videos_beyond_daily_minimum": sum(max(0, n - args.min_videos) for d, n in comp_by_day.items() if d <= args.days),
        "qualifying_days_beyond_required": max(0, len(qual) - args.required_days),
        # 4 share watched
        "videos_on_screen": len(per_video), "visits": len(vrows),
        "videos_completed": len({vid for _, vid in pp["completions"]}),
        "coverage_mean_per_video": r2(statistics.mean(per_video.values()) if per_video else None, 3),
        # 5 leaving
        "early_leaves": sum(v["early_leave"] for v in vrows), "glances": sum(v["glance"] for v in vrows),
        "early_leave_rate": r2(sum(v["early_leave"] for v in vrows) / len(vrows) if vrows else None, 3),
        "leave_share_mean_not_completed": r2(statistics.mean([v["leave_share"] for v in vrows if not v["_done"] and v["leave_share"] != ""]) if any(not v["_done"] for v in vrows) else None, 3),
        # 6 seeks, rewatch, pauses
        "seeks_back": len(back), "seeks_forward": len(pp["seeks"]) - len(back),
        "rewatch_part_taps": pp["verbs"].get("rewatch_part", 0),
        "rewatch_minutes": r2(sum(v["rewatch_s"] or 0 for v in vrows) / 60, 2),
        # counted from pause starts (a pause still open when the app was killed has no end, so no length)
        "pauses": sum(1 for e in pp["ev"] if e["verb"] == "video_pause" and (e.get("result") or {}).get("cause") != "still_paused"),
        "pause_s_total": r2(sum(x["paused_s"] for x in prows), 1),
        "pause_s_median": r2(statistics.median([x["paused_s"] for x in prows]) if prows else None, 1),
        "pauses_per_playing_minute": r2(sum(1 for e in pp["ev"] if e["verb"] == "video_pause" and (e.get("result") or {}).get("cause") != "still_paused") / (play_s / 60) if play_s > 0 else None, 3),
        # 7 speed
        "speed_changes": len(pp["speeds"]),
        "speed_mean": r2(exposure / play_s if play_s > 0 else None, 3),
        "share_time_above_1x": r2(sum(s for k, s in by_rate.items() if float(k) > 1) / rate_total if rate_total else None, 3),
        "share_time_below_1x": r2(sum(s for k, s in by_rate.items() if float(k) < 1) / rate_total if rate_total else None, 3),
        "speed_most_used": max(by_rate, key=by_rate.get) if by_rate else "",
        "speed_last_chosen": pp["speeds"][-1].get("to", "") if pp["speeds"] else "",
        # 8 quizzes
        "quiz_answers_in_video": len(cps), "quiz_skips_in_video": skips_cp,
        "quiz_attempt_rate": r2(len(cps) / (len(cps) + skips_cp) if (cps or skips_cp) else None, 3),
        "quiz_accuracy_in_video": r2(sum(a["correct"] for a in graded) / len(graded) if graded else None, 3),
        "all_answers": len(arows),
        # 9 skipping
        "videos_skipped_in_list": pp["verbs"].get("skipped", 0),
        # 10 rapid answers (response-time effort = share of answers that are not rapid)
        "rapid_answers_fixed": sum(a["rapid_fixed"] for a in arows),
        "rte_fixed": r2(1 - sum(a["rapid_fixed"] for a in arows) / len(arows) if arows else None, 3),
        "rapid_answers_nt10": sum(a["rapid_nt10"] for a in rapid_nt),
        "rte_nt10": r2(1 - sum(a["rapid_nt10"] for a in rapid_nt) / len(rapid_nt) if rapid_nt else None, 3),
        # 11 repeated failure
        "kus_practiced_after_video": len(pp["kurows"]),
        "kus_mastered": sum(k["mastered"] for k in pp["kurows"]),
        "kus_repeated_failure": sum(k["repeated_failure"] for k in pp["kurows"]),
        # 12 feature use (the rest is in feature_use.csv)
        "terms_list_opened": pp["verbs"].get("terms_opened", 0), "terms_opened": pp["verbs"].get("term_opened", 0),
        "level_corrections": pp["verbs"].get("level_corrected", 0),
        "tone_changes": pp["verbs"].get("tone_chosen", 0), "emphasis_choices": pp["verbs"].get("emphasis_chosen", 0),
    }


# ---------------------------------------------------------------- output


CODEBOOK = """# Engagement metrics codebook

Written by `scripts/engagement_metrics.py`. Settings for this run: {settings}

Times are in {tz}. Day 1 is each participant's first day with any activity unless a start date was given. "In window"
means study days 1 to {days}. Only participants who consented to research are included, never researcher accounts.
{demo}

## Sources

- **Event log** (each student's profile): taps and actions on the phone, sent in batches with the phone's own time.
- **Learning sessions** (each student's course state): a stretch in the video feed, which ends after 10 minutes
  without activity or when the student leaves. Each session keeps one playback record per time a video was on screen:
  which seconds of the video played, playing time, position when left, and playing time per speed.
- **Answers** (each student's course state): every answer, with correctness, confidence and response time.

## participants.csv (one row per participant)

| # | Columns | Meaning | Based on |
|---|---|---|---|
| 1 | active_days, active_days_after_window | days in the window with any activity; active days after it (more exposure before the delayed test) | Henrie, Halverson & Graham (2015); Kovanović et al. (2015) |
| 1 | sessions, sessions_per_active_day, session_min_mean/median, feed_minutes_total | learning sessions and their length (first to last activity, includes time paused or on a quiz) | Kovanović et al. (2015): time-on-task depends on how a session ends; the app ends one after 10 min idle |
| 1 | playing_minutes_total | time a video was actually playing: the strictest time-on-task | as above |
| 1 | away_minutes_total | time the app was in the background during sessions | |
| 2 | gap_days_mean, gap_days_sd, longest_break_days | days between consecutive active days in the window; the longest run of inactive days between two active ones | Boroujeni et al. (2016), regularity |
| 2 | hour_concentration, modal_hour | 1 − entropy/log2(24) of playing time by hour of day (0 = spread over the day, 1 = always the same hour); a simplified form of Boroujeni et al.'s hour-of-day regularity, not their exact formula | Boroujeni et al. (2016) |
| 3 | daily_status | one letter per window day: Q = qualifying day (≥{min_videos} videos completed and ≥{min_quizzes} in-video quiz answers), W = watched but not qualifying, A = active without completing a video, . = no activity | Kizilcec, Piech & Schneider (2013): engagement trajectories from per-period status |
| 3 | qualifying_days, _first_half, _second_half, met_study_rule, last_active_day | the study rule (≥{required} qualifying days) and whether use held up or faded | as above |
| 3 | videos_beyond_daily_minimum, qualifying_days_beyond_required | use beyond what the study required: the voluntary part of engagement | |
| 4 | videos_completed, coverage_mean_per_video | completed = the app's rule (≥90% of the video's seconds played in one session); coverage = share of unique seconds played, best visit per video | Guo, Kim & Rubin (2014) |
| 5 | early_leaves, early_leave_rate, glances, leave_share_mean_not_completed | left before half played (the app's own rule); glance = under 10 s played (swiped past); where in the video students left | Kim et al. (2014), in-video dropout |
| 6 | seeks_back, seeks_forward, rewatch_part_taps, rewatch_minutes | seeks from the event log; rewatch = seconds played more than once | Kim et al. (2014); Li et al. (2015) |
| 6 | pauses, pause_s_total, pause_s_median, pauses_per_playing_minute | pauses by the student or by a prompt (not the quiz or terms list holding the video); a pause left and returned to counts once | Li et al. (2015) |
| 7 | speed_changes, speed_mean, share_time_above_1x/below_1x, speed_most_used, speed_last_chosen | speed_mean = video seconds played / playing time; the shares use playing time per speed (newer app builds only) | Li et al. (2015) |
| 8 | quiz_answers_in_video, quiz_skips_in_video, quiz_attempt_rate, quiz_accuracy_in_video, all_answers | in-video quiz answers vs skips; all_answers includes pre-checks and review questions | Koedinger et al. (2015); Guo et al. (2014) |
| 9 | videos_skipped_in_list (+ early_leaves above) | videos skipped from the list | Kizilcec et al. (2013), sampling |
| 10 | rapid_answers_fixed, rte_fixed | answers faster than {rapid}s; response-time effort (RTE) = share not rapid | Wise & Kong (2005) |
| 10 | rapid_answers_nt10, rte_nt10 | the same with a per-question threshold: 10% of that question's median response time (capped at {cap}s), only for questions answered ≥{nt10_min} times | Wise & Ma (2012), normative threshold |
| 11 | kus_practiced_after_video, kus_mastered, kus_repeated_failure | per knowledge unit, answers given after its video was first on screen: mastered = {mastery} correct in a row; repeated failure = ≥{fail_run} wrong in a row and never mastered. Adapted from wheel-spinning (Beck & Gong use 10 attempts; this app gives far fewer per unit) | Beck & Gong (2013) |
| 12 | terms_list_opened, terms_opened, level_corrections, tone_changes, emphasis_choices | feature use; every logged action is counted in feature_use.csv | Henrie et al. (2015); Aleven et al. (2006) for help-seeking (terms) |

Hint use is not measured: the app has no hints.

## Other tables

- **days.csv**: per study day: active, sessions, minutes in feed, playing minutes, videos completed, in-video quiz answers, all answers, qualifying_day, status (as above).
- **sessions.csv**: per session: start, last activity, minutes in feed, away minutes, playing minutes, videos on screen and completed, drift prompts, end_reason (left = the student left; gap = 10 min idle; open = not ended yet).
- **video_visits.csv**: per time a video was on screen: coverage, completed_in_session, early_leave, glance, leave_position_s, leave_share, playing_s, content_played_s, rewatch_s, mean_speed, seconds_by_speed (JSON).
- **pauses.csv**: per pause: video, position, length (paused_s), cause (tap, prompt, other), how it ended (resumed, reached_end, left), came_back (the student left the page paused and came back to it).
- **quiz_answers.csv**: per answer: context (checkpoint = in-video quiz; assessment = pre-check or review bank; next_session = next-day question), KU, correct, confidence, latency_s, rapid_fixed, rapid_nt10 (blank when the question has too few answers), after_video.
- **ku_practice.csv**: per participant and KU: answers after the video, correct, wrong, longest_wrong_run, mastered, repeated_failure.
- **feature_use.csv**: per participant: n_<action> for every action in the event log; prompt_<kind>:<answered|unanswered> for the app's own prompts.
- **events.csv**: the raw event log, one row per event.

## Limits

- Most of this evidence comes from longer MOOC videos, not short-form mobile video.
- These are behavioral measures only (Fredricks, Blumenfeld & Paris, 2004); emotional and cognitive engagement come
  from the interviews and questionnaires (D'Mello, Dieterle & Duckworth, 2017).
- The study rule inflates raw counts; the "beyond" columns are the voluntary part.
- Pauses and per-speed time exist only from the build with pause tracking (2026-12-08); earlier data has none.
"""


def write_csv(path: Path, rows: list[dict]) -> None:
    rows = [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]
    cols: list[str] = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, restval="")
        w.writeheader()
        w.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", type=Path, action="append", required=True, help="a copy of the server's syllabyte.db (repeatable)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--tz", default="Asia/Dubai")
    ap.add_argument("--start-dates", type=Path, help="CSV participant_code,start_date (YYYY-MM-DD): day 1 per participant")
    ap.add_argument("--days", type=int, default=14, help="length of the deployment window")
    ap.add_argument("--required-days", type=int, default=10, help="qualifying days the study requires")
    ap.add_argument("--min-videos", type=int, default=2, help="completed videos for a qualifying day")
    ap.add_argument("--min-quizzes", type=int, default=2, help="in-video quiz answers for a qualifying day")
    ap.add_argument("--rapid-s", type=float, default=3.0, help="fixed rapid-answer threshold, seconds")
    ap.add_argument("--nt10-cap", type=float, default=10.0, help="cap on the per-question NT10 threshold, seconds")
    ap.add_argument("--nt10-min", type=int, default=5, help="answers a question needs before NT10 is used")
    ap.add_argument("--mastery-streak", type=int, default=3)
    ap.add_argument("--fail-run", type=int, default=2, help="wrong answers in a row that count as repeated failure")
    ap.add_argument("--include-all", action="store_true", help="also students without research consent (testing only)")
    ap.add_argument("--include-demo", action="store_true", help="also stand-in playback of videos without a file")
    ap.add_argument("--exclude", action="append", default=[], help="participant code to leave out (repeatable)")
    args = ap.parse_args(argv)

    people, videos, item_ku = load(args.db, args.include_all, set(args.exclude))
    if args.start_dates:
        with args.start_dates.open() as f:
            starts = {r["participant_code"]: date.fromisoformat(r["start_date"]) for r in csv.DictReader(f)}
        for p in people:
            p.start = starts.get(p.code)
    shifted = [p.code for p in people if p.clock_offset_ms]
    if shifted:
        print(f"warning: the study clock was moved for {', '.join(shifted)}; their session and answer times include that shift")
    out = build(people, videos, item_ku, Clock(args.tz), args)
    args.out.mkdir(parents=True, exist_ok=True)
    verbs = sorted({k for r in out.get("feature_use", []) for k in r if k != "participant"})
    out["feature_use"] = [{"participant": r["participant"], **{k: r.get(k, 0) for k in verbs}} for r in out.get("feature_use", [])]
    for name in ("participants", "days", "sessions", "video_visits", "pauses", "quiz_answers", "ku_practice", "feature_use", "events"):
        write_csv(args.out / f"{name}.csv", out.get(name, []))
    settings = ", ".join(f"{k}={v}" for k, v in vars(args).items() if k not in ("db", "out"))
    (args.out / "codebook.md").write_text(CODEBOOK.format(
        settings=settings, tz=args.tz, days=args.days, min_videos=args.min_videos, min_quizzes=args.min_quizzes,
        required=args.required_days, rapid=args.rapid_s, cap=args.nt10_cap, nt10_min=args.nt10_min,
        mastery=args.mastery_streak, fail_run=args.fail_run,
        demo="Stand-in playback (videos without a file) is included." if args.include_demo else "Only real video playback is counted.",
    ))
    print(f"{len(out.get('participants', []))} participants -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
