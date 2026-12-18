"""Paired, third-year mechanism checks. No edits to the archived worlds."""

import csv
import sqlite3
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing

from . import branches, engine
from .report import FOLDER, ROOT, records
from .server import DATABASE, unpack

OUT = ROOT / "runs" / "audit08"
ARMS = ("baseline", "sharing", "leave", "both")


def snapshot(seed):
    path = ROOT / "runs" / DATABASE
    if path.exists():
        with closing(
            sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=120)
        ) as db:
            row = db.execute(
                "SELECT model FROM frames WHERE id=? AND day=720", (seed - 41,)
            ).fetchone()
            if row:
                w = unpack(row[0])
                if (
                    w["seed"] == seed
                    and {**engine.DEFAULTS, **w["cfg"]} == engine.DEFAULTS
                    and w["initial"] == 100
                ):
                    return w
    w = engine.legacy(100, seed)
    for _ in range(720):
        engine.advance(w)
        w["history"].clear()
    return w


class Observation:
    def __init__(self, arm, people):
        self.sharing = arm in ("sharing", "both")
        self.leave = arm in ("leave", "both")
        self.prior = {p["id"]: tuple(p["contract"]) for p in people if p["contract"]}
        self.breaks = {}
        self.offers = set()
        self.counts = Counter()

    def begin(self, w, people):
        before = sum(p["saved_food"] for p in people)
        self.counts["shared"] = (
            branches.share_portions(w, people) if self.sharing else 0
        )
        assert before == sum(p["saved_food"] for p in people)

    def before_market(self, people, price):
        self.resources = {
            p["id"]: (p["cash"] >= price, p["stock"] > 0, p["pantry"]) for p in people
        }

    def classify(self, w):
        day = w["day"]
        c = self.counts
        for i, (firm, end, _) in self.prior.items():
            p = w["people"][i]
            if end == day - 1:
                c["due"] += 1
                if i not in self.ready:
                    c["dueAbsent"] += 1
                elif i not in self.applicants:
                    c["dueNoApplication"] += 1
                elif i not in self.offers:
                    c["dueNoOpening"] += 1
                elif p.get("renewed"):
                    c["onTime"] += 1
                else:
                    c["dueDeclined"] += 1
                if not p.get("renewed") and p.get("worker") == firm:
                    c["rehired"] += 1
            elif end >= day:
                if p.get("excused") == day:
                    c["excused"] += 1
                elif (
                    not p["contract"]
                    or p["contract"][1] != end
                    or p["contract"][0] != firm
                ):
                    c["early"] += 1
                    if i in self.breaks:
                        reason = self.breaks[i]
                    elif any(m[1] == "开工与招聘" for m in p["missed"]):
                        reason = "worker_schedule"
                    else:
                        reason = "other"
                    c["early_" + reason] += 1
                    if reason in ("worker_schedule", "employer_absent"):
                        actor = p if reason == "worker_schedule" else w["people"][firm]
                        clashed = next(
                            (m[2] for m in actor["missed"] if m[1] == "开工与招聘"), ""
                        )
                        cause = {
                            "照护孩子": "Care",
                            "睡眠": "Sleep",
                            "补眠": "Sleep",
                        }.get(clashed, "Other")
                        c[reason + cause] += 1
        assert c["due"] == sum(
            c[k]
            for k in (
                "dueAbsent",
                "dueNoApplication",
                "dueNoOpening",
                "dueDeclined",
                "onTime",
            )
        )
        for i, (afford, stock, pantry) in self.resources.items():
            p = w["people"][i]
            if p["age"] < 18:
                c["childDays"] += 1
                c["childZero"] += not p["meals"]
                continue
            c["adultDays"] += 1
            prior = self.prior.get(i)
            if p.get("renewed") and prior and prior[1] < w["day"] - 1:
                c["delayedRenewals"] += 1
            if p["meals"]:
                continue
            c["zero"] += 1
            if not p["missed_meals"]:
                c["noAttempt"] += 1
            elif not p["ordering"]:
                c["missedMarket"] += 1
            elif not afford and not stock and pantry == 0 and not p["food"]:
                c["noMoneyOrStock"] += 1
            elif afford and pantry == 0 and not p["food"]:
                c["unfilled"] += 1
            else:
                c["otherZero"] += 1
        return c


def trial(args, *, settings=None, metrics=None, observer=Observation):
    seed, arm = args
    w = snapshot(seed)
    if settings:
        w["cfg"].update(settings)
    expected = {
        int(row["day"]): row
        for row in records(FOLDER / "economy07-100-2-1080-market.csv")
        if int(row["seed"]) == seed
    }
    rows = []
    for day in range(721, 1081):
        observation = observer(arm, w["people"])
        engine.advance(w, study=observation)
        s = w["history"].pop()
        check = s.keys() if arm == "baseline" else ("shock", "shockStart", "shockEnd")
        for k in check:
            if str(s[k]) != expected[day][k]:
                raise ValueError((seed, arm, day, k, s[k], expected[day][k]))
        c = observation.classify(w)
        if metrics:
            metrics(w, observation, c)
        counts = {k: s[k] for k in ("contracts", "renewals", "missedMeals", "postings")}
        counts["newHires"] = s["entrants"] - s["declines"]
        rows.append(
            dict(
                seed=seed,
                arm=arm,
                day=day,
                gini=s["gini"],
                living=s["founderHappy"],
                **counts,
                **c,
            )
        )
    return rows


def save(name, rows, folder=OUT):
    keys = list(dict.fromkeys(k for row in rows for k in row))
    with (folder / name).open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=keys, restval=0)
        writer.writeheader()
        writer.writerows(rows)


def run_study(arms=ARMS, runner=trial, out=OUT, prefix="paired"):
    out.mkdir(parents=True, exist_ok=True)
    tasks = [(seed, arm) for arm in arms for seed in (42, 43)]
    total = []
    daily = []
    with ProcessPoolExecutor(max_workers=4) as pool:
        for batch in pool.map(runner, tasks):
            daily.extend(batch)
            first = batch[0]
            sums = Counter()
            for row in batch:
                sums.update(
                    {
                        k: v
                        for k, v in row.items()
                        if k not in ("seed", "arm", "day", "gini", "living")
                    }
                )
            total.append(
                dict(
                    seed=first["seed"],
                    arm=first["arm"],
                    giniEnd=batch[-1]["gini"],
                    meanLiving=round(sum(r["living"] for r in batch) / len(batch), 3),
                    **sums,
                )
            )
            print(
                first["seed"],
                first["arm"],
                sums["zero"],
                sums["onTime"],
                sums["due"],
                flush=True,
            )
    save(f"{prefix}-daily.csv", daily, out)
    save(f"{prefix}.csv", total, out)


if __name__ == "__main__":
    run_study()
