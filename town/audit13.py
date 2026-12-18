"""Long-run checks for the common environment, with no model credentials."""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from . import engine
from .diagnose import save

OUT = Path(__file__).resolve().parents[1] / "runs" / "audit13"
SEEDS = (130701, 130702)


def simulate(seed):
    w = engine.create(100, seed)
    rows = []
    for year in range(1, 4):
        c = Counter()
        for _ in range(360):
            engine.advance(w)
            s = w["history"].pop()
            if any(n > w["initial"] for n in w["actions"].values()):
                raise ValueError("daily action count")
            c["contracts"] += s["contracts"]
            c["output"] += s["output"]
            c["living"] += s["founderHappy"]
            c["food"] += w["foodAudit"]["made"]
            c["waste"] += w["market"]["waste"]
            c["rebates"] += w["fiscal"]["rebates"]
            c["outgoings"] += w["fiscal"]["outgoings"]
            c["daysWithShock"] += int(bool(s["shock"]))
            c["servicePurchases"] += sum(
                v["private"] for k, v in w["industry"].items() if k != "农业"
            )
            c["publicPurchases"] += sum(
                v["public"] for k, v in w["industry"].items() if k != "农业"
            )
            c["jointActions"] += sum(
                row["kind"] == "collective" for row in w["evidence"]
            )
            for p in w["people"]:
                if not p["alive"] or p["born"] == w["day"]:
                    continue
                group = "adult" if p["age"] >= 18 else "child"
                c[group + "Days"] += 1
                c[group + "Zero"] += int(not p["meals"])
                if not p["meals"]:
                    request = p.get("foodRequest")
                    cause = (
                        "absent"
                        if request is None
                        else "cash"
                        if request[1] < request[2] and not p["food"]
                        else "noOrder"
                        if not request[0]
                        else "unfilled"
                        if not p["food"]
                        else "late"
                    )
                    c[group + cause] += 1
                c[group + "Gap"] += max(0, 3 - p["meals"])
                if p.get("identity") or p.get("signals") or p.get("group"):
                    raise ValueError("legacy identity present")
        r = dict(seed=seed, year=year, **c)
        for group in ("adult", "child"):
            days = c[group + "Days"]
            r[group + "ZeroPct"] = (
                round(c[group + "Zero"] * 100 / days, 4) if days else ""
            )
            r[group + "GapPerDay"] = round(c[group + "Gap"] / days, 4) if days else ""
        r.update(
            living=round(c["living"] / 360, 3),
            gini=s["gini"],
            friends=s["ties"],
            couples=s["couples"],
            children=s["children"],
            fund=w["fund"],
            clubs=len(w.get("clubs", {})),
            inventory=w["foodAudit"]["closing"],
        )
        rows.append(r)
        print(
            seed,
            year,
            r["adultZeroPct"],
            r["childZeroPct"],
            r["couples"],
            r["children"],
            r["gini"],
            flush=True,
        )
    return rows


def chinese(rows):
    fields = {
        "seed": "种子",
        "year": "年份",
        "adultDays": "成人观察人日",
        "childDays": "儿童观察人日",
        "adultZero": "成人零餐人日",
        "adultZeroPct": "成人零餐率%",
        "adultGapPerDay": "成人日均缺餐",
        "childZero": "儿童零餐人日",
        "childZeroPct": "儿童零餐率%",
        "childGapPerDay": "儿童日均缺餐",
        "adultcash": "成人零餐时晚市钱不足",
        "adultabsent": "成人零餐时未进晚市",
        "adultunfilled": "成人零餐时足额下单未买到",
        "food": "农业产量",
        "waste": "农业损耗",
        "contracts": "雇佣人日",
        "servicePurchases": "私人服务成交",
        "publicPurchases": "公共服务采购",
        "rebates": "公共返还",
        "outgoings": "公共支出",
        "fund": "公共期末余额",
        "friends": "年末朋友对",
        "couples": "年末伴侣对",
        "children": "年末儿童人数",
        "clubs": "年末社团数",
        "jointActions": "社团共同出资次数",
        "living": "创始人平均生活分",
        "gini": "年末资产基尼",
    }
    return [{label: r.get(k, 0) for k, label in fields.items()} for r in rows]


if __name__ == "__main__":
    import sys

    OUT.mkdir(parents=True, exist_ok=True)
    independent = "--independent" in sys.argv
    seeds = (130811, 130812) if independent else SEEDS
    with ProcessPoolExecutor(max_workers=2) as pool:
        rows = [r for town in pool.map(simulate, seeds) for r in town]
    save("independent.csv" if independent else "annual.csv", rows, OUT)
    if independent:
        save("summary-zh.csv", chinese(rows), OUT)
