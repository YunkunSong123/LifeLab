"""Fresh equal-start worlds. Read-only measurements of the version 0.10 engine."""

import hashlib
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

from . import engine, household
from .diagnose import save

OUT = Path(__file__).resolve().parents[1] / "runs" / "holdout10"
SEEDS = tuple(
    100000
    + int.from_bytes(
        hashlib.sha256(f"LifeLab/0.10/holdout/{i}".encode()).digest()[:4], "big"
    )
    % 900000
    for i in range(1, 5)
)
ARMS = {
    "base": {},
    "flex": {"flex_start": True},
    "half": {"flex_start": True, "recover_food": True, "recovery_percent": 50},
    "full": {"flex_start": True, "recover_food": True, "recovery_percent": 100},
}


def recovery_probe(audit):
    """Measure the exact constraints before the normal lottery. Take no draws."""
    recover = household.recover

    def observe(w, people, discarded, rng, transfer):
        eligible = [
            p
            for p in people
            if p["ordering"] and not p.get("away") and not p["pantry"] and not p["food"]
        ]
        usable = len(discarded) * w["cfg"]["recovery_percent"] // 100
        wanted = min(usable, len(eligible))
        fund = w["fund"]
        sent = recover(w, people, discarded, rng, transfer)
        winners = [p for p in eligible if p.get("recovered_pack")]
        if not (sent == len(winners) == min(fund, wanted) == fund - w["fund"]):
            raise ValueError("recovery lottery or budget mismatch")
        audit.update(
            eligible=len(eligible),
            childEligible=sum(p["age"] < 18 for p in eligible),
            usable=usable,
            atMarket=fund,
            shortSupply=int(usable < len(eligible)),
            shortFunds=int(wanted > fund),
            unfunded=wanted - sent,
            unstocked=len(eligible) - wanted,
            childPacks=sum(p["age"] < 18 for p in winners),
        )
        return sent

    return observe


def run(task):
    seed, arm = task
    cfg = ARMS[arm]
    w = engine.legacy(100, seed, cfg)
    for p in w["people"]:
        assert p["age"] == 22 and engine.net_worth(w, p) == p["cash"] == 100
        assert not any(
            [
                p["links"],
                p["skill"],
                p["contract"],
                p["work"] is not None,
                p["partner"] is not None,
            ]
        )
    daily = []
    annual = []
    streaks = Counter()
    audit = {}
    observer = (
        patch.object(household, "recover", recovery_probe(audit))
        if cfg.get("recover_food")
        else nullcontext()
    )
    with observer:
        for day in range(1, 1081):
            year = (day - 1) // 360 + 1
            if day % 360 == 1:
                totals = {}
            audit.clear()
            opening = w["fund"]
            engine.advance(w)
            stats = w["history"].pop()
            market = w["market"]
            revenue = sum(v for a, b, v, _ in w["ledger"] if b is None)
            spending = sum(v for a, b, v, _ in w["ledger"] if a is None)
            dividend = sum(v for a, b, v, desc in w["ledger"] if desc == "公共返还")
            if opening + revenue - spending != w["fund"]:
                raise ValueError(("public ledger", seed, arm, day))
            if cfg.get("recover_food") and not audit:
                raise ValueError("missing recovery audit")
            row = dict(
                seed=seed,
                arm=arm,
                year=year,
                day=day,
                shock=stats["shock"],
                shockStart=stats["shockStart"],
                shockEnd=stats["shockEnd"],
                adultDays=0,
                childDays=0,
                adultZero=0,
                childZero=0,
                adultGap=0,
                childGap=0,
                adultWeek=0,
                childWeek=0,
                childAbsent=0,
                childFailed=0,
                childOther=0,
                employed=stats["contracts"],
                living=stats["founderHappy"],
                gini=stats["gini"],
                opening=opening,
                revenue=revenue,
                spending=spending,
                dividend=dividend,
                fund=w["fund"],
                price=market["price"],
                waste=market["waste"],
                recovered=market.get("recovered", 0),
                cost=market.get("recoveryCost", 0),
                **audit,
            )
            for p in w["people"]:
                if not p["alive"] or p["born"] == day:
                    continue
                i = p["id"]
                k = "child" if p["age"] < 18 else "adult"
                if i not in totals:
                    totals[i] = dict(
                        seed=seed,
                        arm=arm,
                        year=year,
                        person=i,
                        group=k,
                        days=0,
                        zero=0,
                        week=0,
                        longest=0,
                        gap=0,
                        got=0,
                        worked=0,
                    )
                person = totals[i]
                zero = int(not p["meals"])
                streaks[i] = streaks[i] + 1 if zero else 0
                gap = max(0, 3 - p["meals"])
                row[k + "Days"] += 1
                row[k + "Zero"] += zero
                row[k + "Gap"] += gap
                row[k + "Week"] += int(streaks[i] >= 7)
                person["days"] += 1
                person["zero"] += zero
                person["gap"] += gap
                person["week"] += int(streaks[i] >= 7)
                person["longest"] = max(person["longest"], streaks[i])
                person["got"] += int(p.get("recovered_pack", False))
                person["worked"] += int(p["worker"] is not None)
                if k == "child" and zero:
                    if not p["ordering"]:
                        row["childAbsent"] += 1
                    elif not p["food"]:
                        row["childFailed"] += 1
                    else:
                        row["childOther"] += 1
                if day % 360 == 0:
                    person["net"] = round(engine.net_worth(w, p), 6)
                    person["cash"] = p["cash"]
            assert row["adultDays"] == 100 and stats["founders"] == 100
            assert row["recovered"] == row["cost"]
            daily.append(row)
            if day % 360 == 0:
                annual.extend(totals.values())
                print(seed, arm, day, flush=True)
    save(f"daily-{seed}-{arm}.csv", daily, OUT)
    save(f"people-{seed}-{arm}.csv", annual, OUT)
    return seed, arm


def main():
    OUT.mkdir(exist_ok=True, parents=True)
    tasks = [(seed, arm) for seed in SEEDS for arm in ARMS]
    paths = [
        *Path(__file__).parent.glob("*.py"),
        OUT.parents[1] / "protocol-holdout10.md",
    ]
    frozen = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(paths)
        if p.name != "holdout_report.py"
    }
    manifest = json.dumps(dict(seeds=SEEDS, settings=ARMS, hashes=frozen), indent=2)
    lock = OUT / "manifest.json"
    if lock.exists() and lock.read_text("utf8") != manifest:
        raise ValueError("Existing results have different code or protocol")
    lock.write_text(manifest, "utf8")
    with ProcessPoolExecutor(max_workers=5) as pool:
        for result in pool.map(run, tasks):
            print("done", result, flush=True)


if __name__ == "__main__":
    main()
