"""Recompute the three-year economic audit from daily exports, without inference."""

import csv
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "runs"
if not (FOLDER / "economy07-100-2-1080-market.csv").exists():
    FOLDER = ROOT / "results"


def records(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        yield from csv.DictReader(source)


def summarize(seed, days, people, current):
    trails = defaultdict(list)
    income = defaultdict(Counter)
    pantry = {}
    for row in records(people):
        day = int(row["day"])
        if current:
            key = row["resident"]
            if key in pantry:
                assert int(row["pantry"]) == pantry[key] + 3 * int(row["foodUnits"]) - int(row["localMeals"])
            pantry[key] = int(row["pantry"])
        if row["founder"] != "True":
            continue
        if day == 0:
            assert float(row["netWorth"]) == 100 and not int(row["staff"])
            continue
        data = income[(day - 1) // 360 + 1]
        data["wages"] += int(row["wage"])
        data["paidDays"] += int(int(row["wage"]) > 0)
        data["profit"] += int(row.get("profit", 0))
        data["choices"] += int(row["choices"])
        data["days"] += 1
        data["noMeals"] += int(row["meals"]) == 0
        if day % 360 == 0:
            data["ceiling"] += float(row["skill"]) >= 29.99
        trails[row["resident"]].append(row["dailyRole"])
    assert len(trails) == 100 and all(len(t) == 1080 for t in trails.values())
    for year in (1, 2, 3):
        end = 360 * year
        subset = days[end - 359 : end + 1]
        last = subset[-1]
        assert int(last["day"]) == end and int(last["founders"]) == 100
        assert all(int(r["population"]) - int(r["children"]) == 100 for r in subset)
        totals = Counter()
        for r in subset:
            for k in ("vacancies", "output", "contracts", "missedMeals", "salesUnits",
                      "postings", "renewals", "entrants", "declines", "inputCosts", "repeatSales"):
                totals[k] += int(r.get(k, 0))
            if current:
                assert sum(int(r[k]) for k in ("adultCash", "childCash", "publicCash")) == 10000
                assert int(r["output"]) == int(r["inputCosts"])
                assert int(r["postings"]) == (int(r["vacancies"]) + int(r["renewals"])
                                              + int(r["entrants"]) - int(r["declines"]))
        counts = {}
        for name, role in (("Boss", "雇主"), ("Worker", "受雇")):
            recent = [t[end - 180:end] for t in trails.values()]
            counts["aligned" + name] = sum(
                all(t[i:i + 28].count(role) >= 15 for i in (96, 124, 152)) for t in recent
            )
            counts["majority84" + name] = sum(t[-84:].count(role) >= 43 for t in recent)
            counts["majority180" + name] = sum(t.count(role) >= 91 for t in recent)
            counts["medianDays" + name] = median(t.count(role) for t in recent)
        if current:
            for k, v in counts.items():
                if k in last:
                    assert int(last[k]) == v, (seed, year, k)
        data = income[year]
        assert data["paidDays"] == totals["contracts"]
        out = dict(version="0.7" if current else "0.6", seed=seed, year=year)
        for key in ("population", "children", "gini", "top", "netMedian", "negativeNet",
                    "founderHappy", "activeBoss", "contracts", "stableBoss", "stableWorker"):
            out[key] = last[key]
        out.update(counts)
        out["adults"] = len(trails)
        for k in ("adultCash", "childCash", "publicCash"):
            out[k] = last.get(k, "")
        out["annualNoMealDays"] = data["noMeals"]
        out["annualNoHireDays"] = sum(int(r["contracts"]) == 0 for r in subset)
        out["skillMedian"] = last.get("skillMedian", "")
        out["ceiling"] = data["ceiling"]
        out["meanChoices"] = round(data["choices"] / data["days"], 4)
        out["meanLiving"] = round(mean(float(r["founderHappy"]) for r in subset), 3)
        out["wages"] = data["wages"]
        out["operatingNet"] = data["profit"] if current else ""
        out["meanWage"] = round(data["wages"] / data["paidDays"], 2) if data["paidDays"] else ""
        for k, v in totals.items():
            out["annual_" + k] = v if k in last else ""
        for k in ("entrants", "declines", "vacancies", "postings", "renewals"):
            out["last28_" + k] = sum(int(r[k]) for r in subset[-28:]) if k in last else ""
        for prefix in ("annual_", "last28_"):
            n = out[prefix + "entrants"]
            out[prefix + "declinePct"] = round(100 * out[prefix + "declines"] / n, 2) if n else ""
        if current:
            out["daysNoNewComparison"] = sum(int(r["entrants"]) == 0 for r in subset)
        else:
            out["daysNoNewComparison"] = ""
        yield out


def main():
    rows = []
    starts = {}
    for current in (False, True):
        folder = FOLDER if current else FOLDER / "baseline06"
        source = "economy07" if current else "study"
        resident = "people07" if current else "residents"
        path = folder / f"{source}-100-2-1080-market.csv"
        if not current and not path.exists():
            continue
        all_days = list(records(path))
        for seed in (42, 43):
            days = [r for r in all_days if int(r["seed"]) == seed]
            assert [int(r["day"]) for r in days] == list(range(1081))
            schedule = [(r["day"], r["shock"]) for r in days if r["shockStart"] == r["day"] and r["shock"]]
            if seed in starts:
                print("seed", seed, "same starts", starts[seed] == schedule, "events", len(schedule))
            starts[seed] = schedule
            people = folder / f"{resident}-100-{seed}-1080-market.csv"
            rows.extend(summarize(seed, days, people, current))
    with (FOLDER / "annual07.csv").open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
