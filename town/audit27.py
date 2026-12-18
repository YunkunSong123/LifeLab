"""Offline population stress test with paired starting conditions."""

import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from . import engine, industry


def run(case):
    seed, variant, days = case
    living = variant != "baseline"
    w = engine.create(
        100,
        seed,
        {"survival26": True, "living27": living, "equalRebate27": variant == "equal"},
    )
    totals = Counter()
    reports = []
    for day in range(1, days + 1):
        engine.advance(w)
        alive = [p for p in w["people"] if p["alive"] and p["born"] < day]
        for p in alive:
            totals["personDays"] += 1
            totals["sales"] += p["sales"]
            totals["inputs"] += p["input_cost"]
            if p["age"] >= 18:
                totals["adultDays"] += 1
                if (
                    not p["minutes"].get("工作")
                    and not p["sales"]
                    and not p["paid"]
                    and not p["minutes"].get("照护")
                ):
                    totals["idleDays"] += 1
                    totals["idleCashGain"] += p["cash"] > p["start"]
            if p.get("worker") is not None:
                totals["employeeDays"] += 1
                totals["zeroOutputPaid"] += p["units"] == 0
            totals["zeroMeals"] += not p["meals"]
            totals["work"] += bool(p["minutes"].get("工作"))
            totals["shelter"] += bool(p.get("shelter"))
            totals["forcedRest"] += p.get("restUntil") == day + 1
        for sector, price in industry.PRICES.items():
            row = w["industry"][sector]
            totals["public"] += row["public"] * price
            totals["private"] += row["private"] * price
        for _, _, amount, label in w["ledger"]:
            if label in (
                "劳动与照护分红",
                "缺粮救济",
                "公共返还",
                "补交欠租",
                "劳动工资",
            ):
                totals[label] += amount
        stats = w["history"].pop()
        if day % 90 == 0 or day == days or not stats["population"]:
            reports.append(
                dict(
                    day=day,
                    population=stats["population"],
                    deaths=w["deaths"],
                    gini=stats["gini"],
                    treasury=w["fund"],
                    **totals,
                )
            )
        if not stats["population"]:
            break
    return {
        "seed": seed,
        "variant": variant,
        "version": 27 if living else 26,
        "reports": reports,
    }


if __name__ == "__main__":
    cases = [
        (seed, variant, 1080)
        for seed in (210801, 210802)
        for variant in ("baseline", "hours", "equal")
    ]
    with ProcessPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(run, cases))
    output = Path(__file__).resolve().parents[1] / "output" / "audit27.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(results, ensure_ascii=False, indent=2), "utf8")
    for case in results:
        print(case["seed"], case["variant"], case["reports"][-1])
