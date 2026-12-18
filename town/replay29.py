"""Read-only paired replay using local decisions and archived day boundaries."""

import sqlite3
from contextlib import closing

from . import audit29, crisis29, engine, relief29, server, shocks


def compare(frames, start, end, treatment):
    w = server.unpack(frames[start])
    if treatment != "旧规则":
        w["cfg"].update(crisis29.SETTINGS, weighted29=treatment == "粮价加权")
        # Older snapshots do not carry the end dates of expired disasters.
        w["majorEnds"] = {}
        for day in range(max(1, start - shocks.COOLDOWN_DAYS), start + 1):
            history = server.unpack(frames[day])
            for event in [history.get("shock"), *history.get("regimes", {}).values()]:
                if event and event["name"] in shocks.MAJOR:
                    w["majorEnds"][event["name"]] = event["end"]
    deaths = w["deaths"]
    rows = []
    for day in range(start + 1, end + 1):
        engine.advance(w)
        row = audit29.metrics(w)
        row.update(
            方案=treatment,
            起点=start,
            赠餐=w["market"].get("friendMeals", 0),
            公共购餐=w["market"].get("publicMeals", 0),
            进入救治=sum(
                p.get("careDeadline") == day + relief29.CARE_DAYS for p in w["people"]
            ),
            康复=sum(p.get("recoveredDay") == day for p in w["people"]),
            在治=sum(p["alive"] and "careDeadline" in p for p in w["people"]),
        )
        rows.append(row)
        w["history"].clear()
    print(
        start,
        end,
        treatment,
        "新增死亡",
        w["deaths"] - deaths,
        "期末在治",
        rows[-1]["在治"],
        {
            key: sum(r[key] for r in rows)
            for key in (
                "零餐",
                "产出",
                "服务产出",
                "进入救治",
                "康复",
                "赠餐",
                "公共购餐",
            )
        },
        flush=True,
    )
    return rows


def main():
    with closing(sqlite3.connect(audit29.DB.as_uri() + "?mode=ro", uri=True)) as db:
        frames = dict(db.execute("select day,model from frames where id=1 and day<=88"))
    print(
        "模拟窗口",
        sum(audit29.rehearsal(frames[d], True) for d in (52, 53, 65, 66, 84, 87)),
        flush=True,
    )
    rows = []
    for start, end in ((52, 128), (79, 105)):
        for treatment in ("旧规则", "均分", "粮价加权"):
            rows.extend(compare(frames, start, end, treatment))
    audit29.OUT.mkdir(exist_ok=True, parents=True)
    audit29.save("exclusive29.csv", rows)


if __name__ == "__main__":
    main()
