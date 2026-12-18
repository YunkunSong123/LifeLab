"""Aggregate completed paired days only. Read-only access to study records."""

import json
import sqlite3
from collections import Counter
from contextlib import closing

from . import engine, industry
from .compare25 import frame
from .report25 import town_day


def report(db, folder):
    manifest = json.loads(db.execute("SELECT spec FROM meta").fetchone()[0])
    days = dict(db.execute("SELECT id,max(day) FROM frames GROUP BY id"))
    last = min(days.get(i, 0) for i in (1, 2))
    result = {"共同完成天数": last, "分组": []}
    for arm, label in enumerate(manifest["arms"], 1):
        totals = Counter()
        daily = []
        for day in range(1, last + 1):
            w, log = frame(db, arm, day)
            routes = manifest["assignments"][str(w["seed"])]
            counts, _ = town_day(w, log, routes)
            counts["零产出工作人日"] = sum(
                p["alive"] and bool(p["minutes"].get("工作")) and not p["units"]
                for p in w["people"][: len(routes)]
            )
            counts["未使用服务"] = sum(
                w["industry"][s]["unused"] for s in industry.PRICES
            )
            counts["分红"] = sum(
                v for _, _, v, k in w["ledger"] if k in ("劳动与照护分红", "公共返还")
            )
            totals.update(counts)
            stats = engine.stats(w)
            daily.append(
                {
                    "日": day,
                    "资产基尼": stats["gini"],
                    "前一成占比百分数": stats["top"],
                    "累计死亡": w["deaths"],
                    "欠租人数": sum(
                        p["alive"] and bool(p.get("rentDebt")) for p in w["people"]
                    ),
                    **counts,
                }
            )
        result["分组"].append({"制度": label, "合计": dict(totals), "逐日": daily})
    (folder / "report.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), "utf8"
    )
    return result


if __name__ == "__main__":
    from .launch21 import ROOT

    path = ROOT / "runs/compare27/study.sqlite"
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        print(report(db, path.parent)["共同完成天数"])
