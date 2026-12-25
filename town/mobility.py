"""Exploratory mobility of founders. Average tied ranks, never sort ties by ID."""

import csv
from collections import defaultdict
from statistics import correlation, mean

from .report import FOLDER, records


def ranks(values):
    by_value = defaultdict(list)
    for rank, value in enumerate(sorted(values), 1):
        by_value[value].append(rank)
    return [mean(by_value[v]) for v in values]


def main():
    with (FOLDER / "mobility07.csv").open("w", newline="", encoding="utf-8-sig") as out:
        writer = csv.writer(out)
        writer.writerow(["seed", "start", "end", "founders", "spearman", "initialTop",
                         "finalTop", "keptTop", "initialBottom", "finalBottom", "keptBottom"])
        for seed in (42, 43):
            values = defaultdict(dict)
            for row in records(FOLDER / f"people07-100-{seed}-1080-market.csv"):
                day = int(row["day"])
                if row["founder"] == "True" and day in (360, 720, 1080):
                    values[day][int(row["resident"])] = float(row["netWorth"])
            for a, b in ((360, 720), (720, 1080), (360, 1080)):
                assert sorted(values[a]) == sorted(values[b]) == list(range(100))
                x, y = ([values[d][i] for i in range(100)] for d in (a, b))
                rho = round(correlation(ranks(x), ranks(y)), 4) if min(len(set(x)), len(set(y))) > 1 else ""
                result = [seed, a, b, 100, rho]
                for top in (True, False):
                    sets = []
                    for v in (x, y):
                        cutoff = sorted(v, reverse=top)[9]
                        sets.append({i for i, score in enumerate(v)
                                     if (score >= cutoff if top else score <= cutoff)})
                    result.extend([len(sets[0]), len(sets[1]), len(sets[0] & sets[1])])
                writer.writerow(result)


if __name__ == "__main__":
    main()
