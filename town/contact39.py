"""Read-only invitation outcomes in settled days of one world, from 0.33 onward."""

import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from . import server

STAGES = ("probe39", "probe39b", "formal33", "probe40", "probe40b", "formal34")
EVENTS = (
    "sent",
    "responded",
    "accepted",
    "declined",
    "deferred",
    "expired",
    "cancelled",
    "unscheduled",
    "mutual",
    "met",
    "friends",
    "pendingAtEnd",
    "acceptedAtEnd",
)


def summarize(worlds):
    counts = {
        action: Counter(dict.fromkeys(EVENTS, 0))
        for action in ("meet", "friend", "date")
    }
    seen = set()
    replied = set()
    outstanding = []
    meetings = 0
    for world in worlds:
        outstanding = world.get("invites39", [])
        for event in world.get("evidence", []):
            # Every physical meeting has one 'meeting' event. Only those arranged
            # via invitations (including mutual selections) also have a 'met'.
            if event["kind"] == "meeting":
                meetings += 1
                continue
            if event["kind"] != "invite39":
                continue
            kind = event["event"]
            key = event["id"]
            entry = (key, kind, world["day"] if kind == "deferred" else None)
            if entry in seen:
                continue
            seen.add(entry)
            stats = counts.setdefault(
                event["action"], Counter(dict.fromkeys(EVENTS, 0))
            )
            stats[kind] += 1
            if kind in ("accepted", "declined", "deferred") and key not in replied:
                replied.add(key)
                stats["responded"] += 1
    for item in outstanding:
        field = {"pending": "pendingAtEnd", "accepted": "acceptedAtEnd"}[item["status"]]
        counts.setdefault(item["action"], Counter(dict.fromkeys(EVENTS, 0)))[field] += 1
    total = Counter(meetings=meetings)
    for stats in counts.values():
        total.update(stats)
    return {"total": total, "byAction": counts}


def daily(world):
    return summarize([world])["total"]


def report(db, arm=1, start=1, end=None):
    if arm < 1 or start < 1 or (end is not None and end < start):
        raise ValueError("世界编号或起止日无效")
    days = []

    def frames():
        for day, blob in db.execute(
            "SELECT day,model FROM frames WHERE id=? AND day>=? "
            "AND (? IS NULL OR day<=?) ORDER BY day",
            (arm, start, end, end),
        ):
            days.append(day)
            yield server.unpack(blob)

    result = summarize(frames())
    return {
        "arm": arm,
        "days": [days[0], days[-1]] if days else [],
        "settledDays": len(days),
        "definition": "按区间内发生的邀约事件统计，回应可对应更早的邀约。"
        "接受、婉拒、暂缓都算回应，同一邀约只计一次回应，暂缓另按天计次。"
        "直接互选单列。meetings 为全部见面场次，met 为其中通过邀约或直接互选实现的场次。"
        "新增朋友按对计。待回应和已接受待见面取区间末快照。",
        **result,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=STAGES)
    parser.add_argument("--arm", type=int, default=1)
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--end", type=int)
    args = parser.parse_args()
    path = Path(__file__).resolve().parents[1] / "runs" / args.stage / "study.sqlite"
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        result = report(db, args.arm, args.start, args.end)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
