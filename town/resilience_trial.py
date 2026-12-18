"""Paired third-year diagnostics. All paths start with the same history per seed."""

import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from statistics import mean

from . import engine
from .diagnose import save
from .resilience_start import OUT, START, TOWNS, check_day, previous
from .resilience_start import main as rebuild

ARMS = {
    "control": {},
    "storage": {"reserve_food": True},
    "health": {"nutrition_health": True},
    "growth": {"child_growth": True},
    "combined": {"reserve_food": True, "nutrition_health": True, "child_growth": True},
}


LIMITED = {"limited": {"reserve_food": True, "reserve_capacity": 10}}
SETTINGS = {**ARMS, **LIMITED}


def trial(task):
    seed, arm = task
    w = json.loads((START / f"start-{seed}.json").read_text("utf8"))
    w["cfg"].update(SETTINGS[arm])
    reference = previous(seed)
    streaks = Counter()
    daily = []
    for day in range(721, 1081):
        opening = w["fund"]
        engine.advance(w)
        stats = w["history"].pop()
        old = reference[day - 1]
        check_day(stats, old)
        market = w["market"]
        incoming = sum(v for a, b, v, _ in w["ledger"] if b is None)
        outgoing = sum(v for a, b, v, _ in w["ledger"] if a is None)
        assert opening + incoming - outgoing == w["fund"]
        row = dict(
            seed=seed,
            arm=arm,
            day=day,
            adultDays=0,
            childDays=0,
            adultZero=0,
            childZero=0,
            adultWeek=0,
            childWeek=0,
            adultGap=0,
            childGap=0,
            childReceived=0,
            childFromBank=0,
            adultsBelow80=0,
            childrenBelow80=0,
            workPenalty=0,
            schoolMinutes=0,
            careMinutes=0,
            spending=outgoing,
            fund=w["fund"],
            employed=stats["contracts"],
            output=stats["output"],
            living=stats["founderHappy"],
            gini=stats["gini"],
        )
        for key in (
            "recovered",
            "reserveOpen",
            "reserveStored",
            "reserveReleased",
            "reserveExpired",
            "reserveClose",
            "waste",
            "recoveryCost",
            "storageCost",
        ):
            row[key] = market.get(key, 0)
        row["publicCost"] = row["storageCost"] + row["recoveryCost"]
        assert row["publicCost"] == sum(
            v for a, b, v, k in w["ledger"] if k in ("余货回收处理费", "入库保鲜费")
        )
        assert (
            row["reserveOpen"] + row["reserveStored"]
            == row["reserveReleased"] + row["reserveExpired"] + row["reserveClose"]
        )
        assert row["reserveOpen"] == (daily[-1]["reserveClose"] if daily else 0)
        adults = []
        children = []
        readiness = []
        received = 0
        for p in w["people"]:
            if not p["alive"] or p["born"] == day:
                continue
            i = p["id"]
            kind = "adult" if p["age"] >= 18 else "child"
            zero = int(p["meals"] == 0)
            streaks[i] = streaks[i] + 1 if zero else 0
            row[kind + "Days"] += 1
            row[kind + "Zero"] += zero
            row[kind + "Week"] += int(streaks[i] >= 7)
            row[kind + "Gap"] += max(0, 3 - p["meals"])
            received += int(p.get("recovered_pack", False))
            if kind == "child":
                row["childReceived"] += int(p.get("recovered_pack", False))
                row["childFromBank"] += int(p.get("from_reserve", False))
                if "readiness" in p:
                    readiness.append(p["readiness"])
                    row["schoolMinutes"] += p["school_minutes"]
                    row["careMinutes"] += p["care_minutes"]
            if "nutrition_health" in p:
                health = p["nutrition_health"]
                assert 0 <= health <= 100
                if kind == "adult":
                    adults.append(health)
                    row["adultsBelow80"] += int(health < 80)
                    row["workPenalty"] += int(p["hours"] > 0 and p["health_load"] > 0)
                else:
                    children.append(health)
                    row["childrenBelow80"] += int(health < 80)
        assert received == row["recovered"]
        row.update(
            adultHealth=sum(adults), childHealth=sum(children), readiness=sum(readiness)
        )
        if arm == "control":
            for key in (
                "adultDays",
                "childDays",
                "adultZero",
                "childZero",
                "adultGap",
                "childGap",
                "fund",
                "living",
                "gini",
                "employed",
                "recovered",
                "spending",
                "waste",
            ):
                if str(row[key]) != old[key]:
                    raise ValueError((seed, day, key, row[key], old[key]))
        daily.append(row)
    return daily


def summarize(days):
    first = days[0]

    def total(k):
        return sum(d[k] for d in days)

    def per(k, group, scale=1):
        n = total(group + "Days")
        return round(scale * total(k) / n, 5) if n else ""

    cfg = SETTINGS[first["arm"]]
    result = dict(seed=first["seed"], arm=first["arm"])
    for key in (
        "adultDays",
        "childDays",
        "adultZero",
        "childZero",
        "adultWeek",
        "childWeek",
        "adultGap",
        "childGap",
        "childReceived",
        "childFromBank",
        "adultsBelow80",
        "childrenBelow80",
        "workPenalty",
        "schoolMinutes",
        "careMinutes",
        "recovered",
        "reserveStored",
        "reserveReleased",
        "reserveExpired",
        "waste",
        "recoveryCost",
        "storageCost",
        "publicCost",
        "spending",
        "employed",
        "output",
    ):
        result[key] = total(key)
    result.update(
        reserveClose=days[-1]["reserveClose"],
        adultZeroPct=per("adultZero", "adult", 100),
        childZeroPct=per("childZero", "child", 100),
        adultGapPerDay=per("adultGap", "adult"),
        childGapPerDay=per("childGap", "child"),
        minFund=min(d["fund"] for d in days),
        spendingShare=round(100 * total("publicCost") / total("spending"), 4)
        if total("spending")
        else "",
        adultHealth=per("adultHealth", "adult") if cfg.get("nutrition_health") else "",
        childHealth=per("childHealth", "child") if cfg.get("nutrition_health") else "",
        readiness=per("readiness", "child") if cfg.get("child_growth") else "",
        living=round(mean(d["living"] for d in days), 4),
        giniEnd=days[-1]["gini"],
    )
    return result


def run(arms, prefix):
    OUT.mkdir(exist_ok=True, parents=True)
    if not all((START / f"start-{seed}.json").exists() for seed in TOWNS):
        rebuild()
    tasks = [(seed, arm) for arm in arms for seed in TOWNS]
    daily = []
    summary = []
    with ProcessPoolExecutor(max_workers=4) as pool:
        for days in pool.map(trial, tasks):
            result = summarize(days)
            print(
                result["seed"],
                result["arm"],
                result["adultZero"],
                result["childZero"],
                flush=True,
            )
            daily.extend(days)
            summary.append(result)
    save(prefix + "daily.csv", daily, OUT)
    save(prefix + "annual.csv", summary, OUT)


if __name__ == "__main__":
    import sys

    if "--limited" not in sys.argv:
        run(ARMS, "")
    run(LIMITED, "limited-")
