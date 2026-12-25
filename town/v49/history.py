"""Describe observed first-position choices in an unchanged, fixed prefix of 0.48c."""

import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing

from .. import policy, server
from ..v48c import recovery


def positions(days=30):
    groups = defaultdict(lambda: [Counter(), Counter()])
    counts = Counter()
    path = recovery.FOLDER / "study.sqlite"
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        for day, blob in db.execute(
            "SELECT day,log FROM decisions WHERE id=1 AND day BETWEEN 1 AND ? ORDER BY day",
            (days,),
        ):
            counts["days"] += 1
            for key, row in server.unpack(blob).items():
                if not key.endswith("/work"):
                    continue
                obs = json.loads(row["messages"][1]["content"])
                order = row["menu41"]["position48"]["work"]
                draft = row.get("confirmation33", {}).get("draft", row["attempts"][-1]["raw"])
                if row["status"] != "valid" or policy.fingerprint(draft) != row["draftHash33"]:
                    raise ValueError("复核前的有效选择不可验证")
                selected = row["mapping"][json.loads(draft)["pick"]]
                options = {item["编号"]: item for item in obs["选项"]}
                profiles = []
                for rank, (job, code) in enumerate(order, 1):
                    if not job.startswith("job"):
                        continue
                    item = options[code]
                    price = (
                        item["按历史成交率估算每批毛利"],
                        item["预计常规自营小时"],
                        item["结算说明"]["一批投入"],
                    )
                    profiles.append(price)
                    group = (day, row["route"], job, len(order), price)
                    observed = groups[group][int(rank != 1)]
                    observed["shows"] += 1
                    observed["picks"] += int(selected == job)
                counts["menus"] += 1
                counts["withTies"] += len(set(profiles)) < len(profiles)
                counts["firstPicks"] += int(selected == order[0][0])
    if counts["days"] != days:
        raise ValueError("正式世界已结算的日期不足")
    rates = defaultdict(Counter)
    for (_, model, *_), (first, later) in groups.items():
        if not first or not later:
            continue
        for label in (model, "合计"):
            line = rates[label]
            line["groups"] += 1
            line["firstShows"] += first["shows"]
            line["firstPicks"] += first["picks"]
            line["laterShows"] += later["shows"]
            line["laterWeighted"] += first["shows"] * later["picks"] / later["shows"]
    for line in rates.values():
        line["firstRate"] = line["firstPicks"] / line["firstShows"]
        line["laterRate"] = line["laterWeighted"] / line["firstShows"]
    return {"summary": counts, "matched": dict(rates)}
