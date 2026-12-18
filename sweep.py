"""Offline preflight: no API credentials or disk-heavy daily traces needed."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from pathlib import Path
from statistics import mean, stdev

from lifelab.__main__ import cohort
from lifelab.policy import save
from lifelab.world import new_world, pair_id, step


def experiment(seed):
    base = new_world(100, seed)
    for _ in range(90):
        step(base, "initial")
    owners, workers = cohort(base)
    pairs = {pair_id(a, b) for a in owners for b in workers} - set(base["joins"])
    summary = {"seed": seed, "eligible": len(pairs)}
    for arm in "ABCD":
        w = deepcopy(base)
        for _ in range(90):
            step(w, arm)
        count = len(pairs.intersection(w["joins"]))
        summary[arm] = {
            "new": count,
            "rate": count / len(pairs),
            "bias_events": w["bias_events"],
            "hash": w["events_hash"],
        }
    summary["B-A"] = summary["B"]["rate"] - summary["A"]["rate"]
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=10)
    args = parser.parse_args()
    with ProcessPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(experiment, range(42, 42 + args.seeds)))
    changes = [r["B-A"] for r in results]
    output = Path("runs")
    output.mkdir(exist_ok=True)
    save(output / "sweep.json", results)
    print(
        "Seeds:",
        len(results),
        "mean B-A:",
        mean(changes),
        "SD:",
        stdev(changes) if len(results) > 1 else None,
    )
