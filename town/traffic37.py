"""Read-only comparison of delivered correspondence and rejected attempts."""

import argparse
import json
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from . import server

CAUSES = {"重复正文": "duplicate", "项目在途": "project"}


def normalized(text):
    return "".join(
        c
        for c in unicodedata.normalize("NFKC", text)
        if not c.isspace() and not unicodedata.category(c).startswith("P")
    )


def counts():
    return Counter(
        socialWindows=0,
        delivered=0,
        deliveredWithText=0,
        repeatsAfterFirst=0,
        normalizedRepeatsAfterFirst=0,
        sameTextNewPeer=0,
        returned=0,
        copiedIncomingReturns=0,
        duplicateReturns=0,
        projectReturns=0,
        duplicateAttempts=0,
        projectAttempts=0,
        flaggedWindows=0,
        correctedWindows=0,
    )


def report(db, arm=1, start=1, end=None):
    """Reset first occurrences at start. A correction counts only upon delivery."""
    if arm < 1 or start < 1 or (end is not None and end < start):
        raise ValueError("世界编号与起始日须为正数，结束日不能早于起始日")
    rows = db.execute(
        """SELECT day, model, log FROM frames JOIN decisions USING(id, day)
           WHERE id=? AND day>=? AND (? IS NULL OR day<=?) ORDER BY day""",
        (arm, start, end, end),
    )
    by_model = defaultdict(counts)
    groups = defaultdict(list)
    normalized_seen = set()
    previous_texts = set()
    labels_seen = set()
    has_labels = False
    prompts = defaultdict(set)
    days = []
    for day, frame, log in rows:
        days.append(day)
        world = server.unpack(frame)
        simple = world.get("cfg", {}).get("simple38")
        if simple:
            has_labels = True
        events = defaultdict(list)
        for event in world["evidence"]:
            if event["kind"] in ("message", "returned"):
                if simple:
                    events[event["actor"]].append(event)
                else:
                    events[event["actor"]] = [event]
        for key, row in server.unpack(log).items():
            if not key.endswith("/social"):
                continue
            actor = int(key.rsplit("/", 2)[1])
            stats = by_model[row["route"]]
            stats["socialWindows"] += 1
            phases = row.get("phases31", [])
            flagged = False
            for step in phases:
                for prefix, cause in CAUSES.items():
                    if step.get("error", "").startswith(prefix):
                        stats[cause + "Attempts"] += 1
                        flagged = True
            stats["flaggedWindows"] += flagged
            outgoing = events[actor]
            delivered = sum(event["kind"] == "message" for event in outgoing)
            stats["delivered"] += delivered
            stats["correctedWindows"] += flagged and delivered > 0
            if simple:
                stats["multiRecipientWindows"] += delivered > 1
            for event in outgoing:
                if event["kind"] == "returned":
                    stats["returned"] += 1
                    reason = event["reason"]
                    stats["copiedIncomingReturns"] += reason == "与近期来信逐字相同"
                    for prefix, cause in CAUSES.items():
                        if reason.startswith(prefix):
                            stats[cause + "Returns"] += 1
                    continue
                text = event["text"]
                if not text.strip():
                    continue
                # Before 0.30 the delivered event omitted the action.
                action = event["action"] if "action" in event else row["result"][0]
                pair = (actor, event["peer"], action)
                exact = (*pair, text)
                if simple and action == "mail":
                    stats["deliveredWithLabel"] += 1
                    stats["labelRepeatsAfterFirst"] += exact in labels_seen
                    labels_seen.add(exact)
                    continue
                stats["deliveredWithText"] += 1
                clean = (*pair, normalized(text))
                stats["repeatsAfterFirst"] += exact in groups
                stats["normalizedRepeatsAfterFirst"] += clean in normalized_seen
                normalized_seen.add(clean)
                sender_text = (actor, action, text)
                if exact not in groups and sender_text in previous_texts:
                    stats["sameTextNewPeer"] += 1
                previous_texts.add(sender_text)
                groups[exact].append(day)
                if phases and phases[-1]["phase"] == "target":
                    prompts[exact].add(phases[-1]["prompt"])

    total = counts()
    if has_labels:
        for stats in [total, *by_model.values()]:
            stats.update(
                deliveredWithLabel=0, labelRepeatsAfterFirst=0, multiRecipientWindows=0
            )
    for stats in by_model.values():
        total.update(stats)
    top = []
    for group, dates in sorted(groups.items(), key=lambda item: -len(item[1]))[:10]:
        if len(dates) < 2:
            break
        actor, peer, action, _ = group
        top.append(
            {
                "actor": actor,
                "peer": peer,
                "action": action,
                "days": dates,
                "distinctTargetPrompts": len(prompts[group]),
            }
        )
    definition = (
        "重复只看区间内非空送达。同发件人、收件人和原行动逐字比较，首封不计重复。"
        "标准化另做 NFKC 并去标点和空白。"
        "sameTextNewPeer 统计同发件人同行动同正文首次改发其他对象。"
        "correctedWindows 仅计重复正文或项目在途重答后实际送达的窗口。"
    )
    if has_labels:
        definition = (
            "送达和标签按收件人逐人计数，一次送达多人的社交窗口只计一次。"
            "同发件人向同一对象重复同一标签，从第二次起计入 labelRepeatsAfterFirst。"
            "标签不计入自由正文、逐字重发或改发他人。"
        )
    return {
        "arm": arm,
        "days": [days[0], days[-1]] if days else [],
        "settledDays": len(days),
        "definition": definition,
        "total": total,
        "byModel": dict(by_model),
        "top": top,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage")
    parser.add_argument("--arm", type=int, default=1)
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--end", type=int)
    args = parser.parse_args()
    runs = Path(__file__).resolve().parents[1] / "runs"
    path = (runs / args.stage / "study.sqlite").resolve()
    if path.parent.parent != runs or not path.is_file():
        parser.error("找不到该阶段的实验数据库")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        result = report(db, args.arm, args.start, args.end)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
