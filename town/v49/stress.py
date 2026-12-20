"""Paired full-length runs of the existing rule controller. No model calls."""

from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from unittest.mock import patch

from .. import clockwork, engine, launch21, launch43, launch44

SEEDS = (490101, 490102, 490103, 490201, 490202, 490203)
DAYS = 1080


def stress(seed, revised, days=DAYS):
    from . import protocol

    stats = defaultdict(Counter)
    shifts = {}
    gini = []
    with protocol.careers() if revised else nullcontext():
        produce = clockwork.produce
        advance = engine.advance

        def record_shift(w, p, r):
            owner = w["people"][p["worker"]] if p["worker"] is not None else p
            job = engine.JOBS[owner["work"]]
            if p["id"] in shifts:
                raise ValueError("重复结算工作")
            produce(w, p, r)
            shifts[p["id"]] = job
            row = stats[job]
            row["shifts"] += 1
            row["hours"] += p["minutes"]["工作"] / 60
            row["endEnergy"] += p["energy"]
            row["exhausted"] += p["energy"] < 15
            row["zeroOutput"] += p["units"] == 0
            if revised:
                work = p["shift49"]
                if work["职业"] != job or work["工时"] * 60 != p["minutes"]["工作"]:
                    raise ValueError("职业记录与工作分钟不符")
                row["impulse"] += work["工作心情刺激"]
                row["matched"] += work["兴趣相符"]

        def record_day(w):
            shifts.clear()
            advance(w)
            gini.append(
                engine.gini(
                    [
                        max(0, engine.net_worth(w, p))
                        for p in w["people"]
                        if p["alive"] and p["age"] >= 18
                    ]
                )
            )
            for actor, job in shifts.items():
                person = w["people"][actor]
                row = stats[job]
                row["drive"] += person["drive"]
                row["happy"] += person["welfare"]
                if person["worker"] is not None:
                    row["employee"] += 1
                    row["wages"] += person["paid"]
                elif not person["staff"]:
                    row["solo"] += 1
                    row["profit"] += person["profit"]
                    row["loss"] += person["profit"] < 0

        with (
            patch.object(clockwork, "produce", record_shift),
            patch.object(engine, "advance", record_day),
            patch.dict(launch21.STAGES, {"formal": ([seed], days)}),
        ):
            result = launch43.stress(seed, settings=launch44.SETTINGS)
    return {
        **result,
        "career49": revised,
        "occupations": dict(stats),
        "meanGini": sum(gini) / len(gini),
        "last90Gini": sum(gini[-90:]) / len(gini[-90:]),
    }


def paired():
    with ProcessPoolExecutor(max_workers=4) as pool:
        tasks = [pool.submit(stress, seed, variant) for seed in SEEDS for variant in (False, True)]
        return [task.result() for task in tasks]
