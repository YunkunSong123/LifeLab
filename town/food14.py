"""Four paired food policies. Daily observation only, no model calls."""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean, pstdev

from . import engine
from .diagnose import save

OUT = Path(__file__).resolve().parents[1] / "runs" / "audit14"
SEEDS = (140201, 140202)
NOW = dict(recover_food=True, recovery_percent=50)
FIXED = dict(**NOW, reserve_food=True, reserve_capacity=10)
POLICIES = {
    "原制度": {},
    "当晚回收": NOW,
    "固定仓": FIXED,
    "按需仓": dict(**FIXED, adaptive_reserve=True),
}


def simulate(task):
    seed, arm = task
    w = engine.create(100, seed, POLICIES[arm])
    streak = Counter()
    rows = []
    for d in range(1, 1081):
        engine.advance(w)
        stats = w["history"].pop()
        m = w["market"]
        row = dict(
            seed=seed,
            arm=arm,
            day=d,
            shock=stats["shock"],
            start=stats["shockStart"],
            end=stats["shockEnd"],
            food=w["foodAudit"]["made"],
            supply=m["supply"],
            demand=m["demand"],
            price=m["price"],
            tight=int(m["demand"] > m["supply"]),
            waste=m["waste"],
            spending=w["fiscal"]["outgoings"],
            fund=w["fund"],
            adults=0,
            kids=0,
            adultZero=0,
            kidZero=0,
            adultGap=0,
            kidGap=0,
            adultWeek=0,
            kidWeek=0,
            kidReleased=0,
            adultReleased=0,
            living=stats["founderHappy"],
            gini=stats["gini"],
        )
        for k in (
            "eligible",
            "unserved",
            "recovered",
            "reserveOpen",
            "reserveStored",
            "reserveReleased",
            "reserveExpired",
            "reserveClose",
            "storageCost",
            "recoveryCost",
        ):
            row[k] = m.get(k, 0)
        row["reserveTarget"] = m.get("reserveTarget", 10 if arm == "固定仓" else 0)
        row["cost"] = row["storageCost"] + row["recoveryCost"]
        row["loss"] = row["waste"] + row["reserveExpired"]
        received = 0
        for p in w["people"]:
            if not p["alive"] or p["born"] == d:
                continue
            group = "adult" if p["age"] >= 18 else "kid"
            row[group + "s"] += 1
            row[group + "Zero"] += int(not p["meals"])
            row[group + "Gap"] += max(0, 3 - p["meals"])
            row[group + "Released"] += int(p.get("from_reserve", False))
            streak[p["id"]] = streak[p["id"]] + 1 if not p["meals"] else 0
            row[group + "Week"] += int(streak[p["id"]] >= 7)
            received += int(p.get("recovered_pack", False))
        assert (
            row["eligible"] == received + row["unserved"]
            and row["recovered"] == received
        )
        assert row["reserveReleased"] == row["adultReleased"] + row["kidReleased"]
        assert row["reserveOpen"] == (rows[-1]["reserveClose"] if rows else 0)
        assert (
            row["reserveOpen"] + row["reserveStored"]
            == row["reserveExpired"] + row["reserveReleased"] + row["reserveClose"]
        )
        assert row["cost"] == sum(
            v for a, b, v, k in w["ledger"] if k in ("余货回收处理费", "入库保鲜费")
        )
        rows.append(row)
        if d % 360 == 0:
            print(seed, arm, d, flush=True)
    return rows


def summary(rows, period):
    def total(key):
        return sum(r[key] for r in rows)

    def ratio(x, y, multiplier=1):
        return round(total(x) * multiplier / total(y), 5) if total(y) else ""

    volumes = [r["food"] for r in rows]
    return {
        "种子": rows[0]["seed"],
        "制度": rows[0]["arm"],
        "年份": period,
        "成人零餐率%": ratio("adultZero", "adults", 100),
        "儿童零餐率%": ratio("kidZero", "kids", 100),
        "成人日均缺餐": ratio("adultGap", "adults"),
        "儿童日均缺餐": ratio("kidGap", "kids"),
        "成人零餐人日": total("adultZero"),
        "儿童零餐人日": total("kidZero"),
        "成人观察人日": total("adults"),
        "儿童观察人日": total("kids"),
        "连续零餐第七天起人日": total("adultWeek") + total("kidWeek"),
        "到场空手人次": total("unserved"),
        "订单超供天数": total("tight"),
        "日产量变异系数": round(pstdev(volumes) / mean(volumes), 5)
        if mean(volumes)
        else "",
        "生产份数": total("food"),
        "含过期总损耗": total("loss"),
        "损耗占产量%": ratio("loss", "food", 100),
        "当晚直发": total("recovered") - total("reserveReleased"),
        "入库": total("reserveStored"),
        "出库": total("reserveReleased"),
        "其中儿童出库": total("kidReleased"),
        "过期": total("reserveExpired"),
        "期末库存": rows[-1]["reserveClose"],
        "回收及保鲜费": total("cost"),
        "占公共支出%": ratio("cost", "spending", 100),
        "最低财政余额": min(r["fund"] for r in rows),
        "创始人生活分": round(mean(r["living"] for r in rows), 3),
        "期末基尼": rows[-1]["gini"],
    }


def report(paths):
    groups = {}
    annual = []
    full = []
    assert len(paths) == len(SEEDS) * len(POLICIES)
    for rows in paths:
        assert [r["day"] for r in rows] == list(range(1, 1081))
        seed = rows[0]["seed"]
        calendar = [(r["shock"], r["start"], r["end"]) for r in rows]
        assert groups.setdefault(seed, calendar) == calendar
        full.append(summary(rows, "合计"))
        for year in range(3):
            annual.append(summary(rows[year * 360 : year * 360 + 360], year + 1))
    save("summary-zh.csv", full, OUT)
    save("annual-zh.csv", annual, OUT)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True, parents=True)
    tasks = [(seed, arm) for seed in SEEDS for arm in POLICIES]
    with ProcessPoolExecutor(max_workers=4) as pool:
        paths = list(pool.map(simulate, tasks))
    report(paths)
    save("daily.csv", [r for rows in paths for r in rows], OUT)
