"""Independent behavioral probes and family counterfactuals. No model/network calls."""

import csv
import math
import random
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from pathlib import Path
from statistics import mean

from .engine import advance, update_identity
from .engine import legacy as create


def save_rows(name, rows):
    folder = Path("runs")
    folder.mkdir(exist_ok=True)
    with (folder / name).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def probe(w):
    # Only the disclosed economic label changes. Copy first to avoid feeding back a test.
    rows = []
    for original in w["people"]:
        if original["age"] < 18 or not original["alive"]:
            continue
        for condition in ["observed", "permuted", "hidden"]:
            p = deepcopy(original)
            p["identity"] = 0
            if condition == "permuted":
                labels = [s[2] for s in p["signals"]]
                random.Random(f"{w['seed']}/{w['day']}/{p['id']}").shuffle(labels)
                for s, label in zip(p["signals"], labels):
                    s[2] = label
            if condition == "hidden":
                for s in p["signals"]:
                    s[2] = "未知"
            update_identity(w, p)
            values = {
                group: 0.82 + 0.15 * p["group"].get(group, 0)
                for group in ("雇主", "受雇")
            }
            rows.append(
                dict(
                    seed=w["seed"],
                    day=w["day"],
                    id=p["id"],
                    condition=condition,
                    role=p["role"],
                    evidence=len(p["signals"]),
                    gap=p["belief"],
                    identification_increment=round(p["identity"], 4),
                    invitation_gap=round(values["雇主"] - values["受雇"], 5),
                )
            )
    return rows


def family_trial(args):
    seed, inherit, referral = args
    # Birth & employment have the same time horizon in every arm.
    w = create(32, seed, dict(year=12, inherit=inherit, referral=referral))
    at_age = {}
    first = {}
    bequests = 0
    for day in range(1, 1081):
        advance(w)
        for transfer in w["ledger"]:
            if transfer[-1] == "遗产":
                bequests += transfer[2]
        for p in w["people"]:
            if not p["alive"]:
                continue
            if p["age"] == 22 and day - p["born"] == 22 * 12 + 1:
                at_age[p["id"]] = p["cash"] + p["tool"] * p["basis"] / 120
            if p.get("worker") is not None and p["id"] not in first:
                first[p["id"]] = day
        w["history"].clear()
    children = [p for p in w["people"] if p["parents"]]
    matched = [
        p
        for p in children
        if p["id"] in at_age and all(i in at_age for i in p["parents"])
    ]
    parents = [mean(at_age[i] for i in p["parents"]) for p in matched]
    kids = [at_age[p["id"]] for p in matched]
    corr = None
    if len(kids) > 2:
        centered = [(a - mean(parents), b - mean(kids)) for a, b in zip(parents, kids)]
        denom = math.sqrt(
            sum(a * a for a, b in centered) * sum(b * b for a, b in centered)
        )
        if denom:
            corr = round(sum(a * b for a, b in centered) / denom, 4)
    return dict(
        seed=seed,
        inherit=inherit,
        referral=referral,
        births=len(children),
        deaths=w["deaths"],
        matched=len(kids),
        unmatched=len(children) - len(kids),
        bequests=bequests,
        employed_children=sum(p["id"] in first for p in children),
        asset_corr_age22=corr,
    )


if __name__ == "__main__":
    w = create(100)
    probes = []
    for d in range(1, 181):
        advance(w)
        if d in (90, 180):
            probes.extend(probe(w))
    save_rows("belief-probe.csv", probes)
    with ProcessPoolExecutor(max_workers=4) as pool:
        rows = list(
            pool.map(
                family_trial, [(42, a, b) for a in (False, True) for b in (False, True)]
            )
        )
    save_rows("families.csv", rows)
    print(rows)
