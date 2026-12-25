"""Describe food access by prior-day resources. This does not alter choices."""

import csv
from collections import Counter, defaultdict

from .report import FOLDER, records


def main():
    prices = {(int(r["seed"]), int(r["day"])): int(r["price"])
              for r in records(FOLDER / "economy07-100-2-1080-market.csv")}
    groups = defaultdict(Counter)
    for seed in (42, 43):
        previous = {}
        for r in records(FOLDER / f"people07-100-{seed}-1080-market.csv"):
            day = int(r["day"])
            key = r["resident"]
            if key in previous:
                cash, pantry = previous[key]
                cohort = "founder" if r["founder"] == "True" else "child"
                affordable = cash >= prices[seed, day - 1]
                label = (seed, (day - 1) // 360 + 1, cohort, affordable)
                bucket = groups[label]
                bucket["personDays"] += 1
                bucket["emptyStart"] += pantry == 0
                bucket["noMeals"] += int(r["meals"]) == 0
                bucket["missedAttempts"] += int(r["missedMeals"])
                bucket["noFoodReceived"] += int(r["foodUnits"]) == 0
                bucket["noPaidWork"] += int(r["wage"]) == 0
            previous[key] = int(r["cash"]), int(r["pantry"])
    with (FOLDER / "food-access07.csv").open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(["seed", "year", "cohort", "priorCashAtLeastPrice", *next(iter(groups.values()))])
        for label, totals in sorted(groups.items()):
            writer.writerow([*label, *totals.values()])


if __name__ == "__main__":
    main()
