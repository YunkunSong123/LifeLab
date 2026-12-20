"""Offline validation of a fresh town with the revised rules and numbered menus."""

import argparse
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

from . import engine, launch21, launch40, launch41, shocks

SETTINGS = {**launch40.SETTINGS, "balance42": True}


def stress(seed, *, balanced=True):
    """Rule agents exercise longer-lived states. They never call a language model."""
    w = engine.create(100, seed, SETTINGS if balanced else launch40.SETTINGS)
    totals = Counter()
    deaths = Counter()
    first_loss = None
    for day in range(1, launch21.STAGES["formal"][1] + 1):
        previous = w.get("materials", 0) - w.get("rawUsed42", 0)
        last_end = max(w.get("majorEnds", {}).values(), default=-shocks.COOLDOWN_DAYS)
        engine.advance(w)
        if balanced and (
            w["rawCarry42"] + w["rawExpired42"] != previous
            or not 0 <= w["rawUsed42"] <= w["materials"]
        ):
            raise ValueError(f"原料不守恒 {seed}/{day}")
        major = {
            name
            for name, end in w.get("majorEnds", {}).items()
            if end >= day and name in shocks.MAJOR
        }
        if len(major) > 1:
            raise ValueError(f"重大灾害叠加 {seed}/{day}")
        # A continuing outbreak extends its last active day, without a new draw.
        event = w.get("shock") or {}
        if event.get("name") in shocks.MAJOR and event["start"] == day:
            if day <= last_end + shocks.COOLDOWN_DAYS:
                raise ValueError(f"重大灾害冷却未结束 {seed}/{day}")
            totals["重大灾害"] += 1
        totals["完整日"] += 1
        totals["原料配给日"] += int(w["rationed"])
        totals["结转原料"] += w.get("rawCarry42", 0)
        totals["定向服务"] += len(w.get("support42", {}).get("orders", []))
        totals["改革生效日数"] += int(shocks.active(w, "reform"))
        totals["免费技能课"] += sum(why == "免费技能课" for _, _, _, why in w["ledger"])
        totals["转账"] += len(w["ledger"])
        for p in w["people"]:
            if p.get("deathDay") == day:
                first_loss = first_loss or day
                deaths[p["deathCause"]] += 1
            if p["alive"] and p["born"] < day:
                if sum(p["minutes"].values()) != 1440:
                    raise ValueError(f"日程不守恒 {seed}/{day}/{p['id']}")
                if (
                    p.get("freeCourse42") == day
                    and sum(
                        b - a for a, b, title, _, _ in p["plan"] if title == "技能课"
                    )
                    != 60
                ):
                    raise ValueError(f"免费课缺少时段 {seed}/{day}/{p['id']}")
                totals["居民日"] += 1
                totals["零餐人日"] += int(p["meals"] == 0)
    return {
        "seed": seed,
        "balanced": balanced,
        "rules": dict(totals),
        "survivingFounders": sum(p["alive"] for p in w["people"][:100]),
        "firstLoss": first_loss,
        "deaths": dict(deaths),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stress", action="store_true", help="Also run both 1080-day rule simulations"
    )
    args = parser.parse_args()
    seeds = launch21.STAGES["formal"][0]
    result = {
        "mode": "local-only",
        "modelRequests": 0,
        "costCNY": 0,
        "replay": [launch41.offline(seed, balanced=True) for seed in seeds],
    }
    if args.stress:
        with ProcessPoolExecutor(max_workers=2 * len(seeds)) as pool:
            jobs = [
                pool.submit(stress, seed, balanced=flag)
                for seed in seeds
                for flag in (False, True)
            ]
            result["stress"] = [job.result() for job in jobs]
    print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
