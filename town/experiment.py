"""Run paired, fully offline experiments using the same engine as the live console."""

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean

from .engine import advance, friends, net_worth, stats
from .engine import legacy as create
from .shocks import REGIMES

SCENARIOS = {
    **{k: {"event_rate": 0, "scenario": k} for k in REGIMES},
    "market": {},
    "automation": {"event_rate": 0, "scenario": "automation"},
    "expanded": {"event_rate": 0, "scenario": "automation", "seats": 12},
    "wave": {"event_rate": 0, "scenario": "wave"},
    "insured": {"event_rate": 0, "scenario": "wave", "sick_pay": 8},
    "quiet": {"event_rate": 0},
    "eight_hours": {"work_limit": 8},
    "six_hours": {"work_limit": 6},
    "childcare": {"public_care": True},
    "basic_income": {"guarantee": 8},
    "no_feedback": {"learning": False},
    "with_feedback": {"learning": True},
    "no_hiring": {"hiring": False},
    "day_jobs": {"term": 1},
    "paid": {"compute": "paid"},
    "universal": {"compute": "universal"},
}


def resident_rows(w, arm):
    for p in w["people"]:
        if not p["alive"]:
            continue
        observed = w["day"] > 0 and p["born"] < w["day"]
        yield dict(
            seed=w["seed"],
            arm=arm,
            day=w["day"],
            resident=p["id"],
            founder=p["id"] < w["initial"],
            age=p["age"],
            policy="offline-rule",
            cash=p["cash"],
            netWorth=round(net_worth(w, p), 4),
            loan=p.get("loan", 0),
            home=bool(p.get("home")),
            tool=p["tool"],
            dailyRole=p["history"][-1] if p["history"] else "",
            rollingRole=p["role"],
            staff=len(p.get("staff", [])),
            employer=p.get("worker"),
            wage=p.get("paid", 0),
            sales=p.get("sales", 0),
            profit=p.get("profit", 0),
            inputCost=p["input_cost"],
            compared=int(p.get("compared", False)),
            declined=int(p.get("declined", False)),
            general=round(p["general"], 4),
            peakSpecialty=round(max(p["specialty"]), 4),
            bossDays84=p["labor_days"][-84:].count("雇主")
            if len(p["labor_days"]) >= 84
            else None,
            workerDays84=p["labor_days"][-84:].count("受雇")
            if len(p["labor_days"]) >= 84
            else None,
            skill=round(p["skill"], 4),
            friends=len(friends(w, p)),
            partner=p["partner"],
            workMinutes=p["minutes"].get("工作", 0),
            sleepMinutes=p["minutes"].get("睡眠", 0),
            freeMinutes=p.get("free", 0),
            meals=p.get("meals", 0),
            localMeals=p.get("local_meals", 0),
            foodUnits=p.get("food", 0),
            pantry=p["saved_food"],
            missedMeals=p.get("missed_meals", 0),
            choices=len(p["decisions"]),
            welfare=p["welfare"] if observed else None,
            mood=p["mood"] if observed else None,
        )


def trial(args, resident_path=None):
    seed, n, days, arm = args
    w = create(n, seed, SCENARIOS[arm])
    rows = []
    output = (
        resident_path.open("w", newline="", encoding="utf-8-sig")
        if resident_path
        else None
    )
    try:
        for day in range(days + 1):
            if day:
                advance(w)
            rows.append(
                dict(seed=seed, arm=arm, **(w["history"][-1] if day else stats(w)))
            )
            if output:
                if not day:
                    writer = csv.DictWriter(
                        output, fieldnames=next(resident_rows(w, arm))
                    )
                    writer.writeheader()
                writer.writerows(resident_rows(w, arm))
    finally:
        if output:
            output.close()
    return rows


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seeds", type=int, default=5)
    p.add_argument("--days", type=int, default=360)
    p.add_argument("--size", type=int, default=100)
    p.add_argument(
        "--residents", action="store_true", help="Export a daily resident CSV per world"
    )
    p.add_argument("--arms", nargs="+", choices=SCENARIOS, default=list(SCENARIOS))
    args = p.parse_args()
    if (
        min(args.size, args.seeds) < 1
        or args.days < 0
        or len(set(args.arms)) != len(args.arms)
    ):
        p.error(
            "Use a positive size and seed count, nonnegative days and distinct arms."
        )
    tasks = [
        (seed, args.size, args.days, arm)
        for seed in range(42, 42 + args.seeds)
        for arm in args.arms
    ]
    path = (
        Path("runs")
        / f"economy07-{args.size}-{args.seeds}-{args.days}-{'-'.join(args.arms)}.csv"
    )
    path.parent.mkdir(exist_ok=True)
    resident_paths = [
        path.parent / f"people07-{n}-{seed}-{days}-{arm}.csv"
        if args.residents
        else None
        for seed, n, days, arm in tasks
    ]
    with ProcessPoolExecutor(max_workers=4) as pool:
        rows = [r for result in pool.map(trial, tasks, resident_paths) for r in result]
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(path)
    for arm in args.arms:
        end = [r for r in rows if r["arm"] == arm and r["day"] == args.days]
        print(
            arm,
            {
                k: round(mean(r[k] for r in end), 4)
                for k in ("gini", "contracts", "stableBoss", "stableWorker")
            },
            "both",
            sum(bool(r["stableBoss"] and r["stableWorker"]) for r in end),
        )


if __name__ == "__main__":
    main()
