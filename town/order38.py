"""Read-only list position diagnostics for settled 0.32 daily interactions."""

import argparse
import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from . import choice31, decision31, server, simple38, social30


def positions(row):
    answer, prompts = decision31.replay(row)
    # Daily signals have no confirmation. Use the final target prompt even on retry.
    if row["phases31"][-1]["phase"] != "target":
        raise ValueError("日常互动缺少最终名单")
    text = prompts[-1][1]["content"]
    roster = [int(number) for number in re.findall(r"^(\d+) ", text, re.MULTILINE)]
    chosen = [int(name.rsplit("#", 1)[1]) for name in social30.recipients(answer)]
    if (
        not chosen
        or not set(chosen).issubset(roster)
        or len(set(roster)) != len(roster)
    ):
        raise ValueError("实际选人和最终名单不符")
    menu = choice31.build(row["messages"], row["mapping"])
    simple38.action_menu(menu)
    action, _, mood = answer["message"].partition(" · ")
    return Counter(
        sends=1,
        recipients=len(chosen),
        multi=int(len(chosen) > 1),
        includesFirst=int(roster[0] in chosen),
        exactPrefix=int(set(chosen) == set(roster[: len(chosen)])),
        expectedFirstIfUniform=len(chosen) / len(roster),
        firstAction=int(action == menu["signals"][0]),
        withMood=int(bool(mood)),
        firstMood=int(mood == menu["moods"][0]),
    )


def report(db, arm=1, start=1, end=None):
    if arm < 1 or start < 1 or (end is not None and end < start):
        raise ValueError("世界编号或起止日无效")
    by_model = defaultdict(Counter)
    total, actions, moods = Counter(), Counter(), Counter()
    days = []
    for day, blob in db.execute(
        "SELECT day,log FROM decisions WHERE id=? AND day>=? "
        "AND (? IS NULL OR day<=?) ORDER BY day",
        (arm, start, end, end),
    ):
        days.append(day)
        for key, row in server.unpack(blob).items():
            if not key.endswith("/social") or row["result"][0] != "mail":
                continue
            stats = positions(row)
            total.update(stats)
            by_model[row["route"]].update(stats)
            action, _, mood = row["result"][1].partition(" · ")
            actions[action] += 1
            moods[mood or "未附心情"] += 1
    return {
        "arm": arm,
        "days": [days[0], days[-1]] if days else [],
        "definition": "每次日常互动只计一次。includesFirst 统计选中名单首人，"
        "exactPrefix 统计所选集合恰为名单前同等人数。expectedFirstIfUniform "
        "按每次实际选人数除以该次名单人数求和，仅作均匀选人的描述性参照。",
        "total": total,
        "byModel": dict(by_model),
        "actions": actions,
        "moods": moods,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("probe38b", "formal32"))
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
