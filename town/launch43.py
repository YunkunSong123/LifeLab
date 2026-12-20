"""Offline validation of a fresh town with balance43 institutional & protocol fixes."""

import argparse
import json
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor

from . import engine, industry, launch21, launch41, launch42, shocks

SETTINGS = {**launch42.SETTINGS, "balance43": True}


def stress(seed, *, revised=True, settings=None):
    """Rule agents exercise 1080-day dynamics. Never invokes a language model."""
    w = engine.create(100, seed, settings or (SETTINGS if revised else launch42.SETTINGS))
    farms = {f"job{i}" for i, sector in enumerate(industry.SECTORS) if sector == "农业"}
    totals = Counter()
    deaths = Counter()
    sectors = defaultdict(Counter)
    first_loss = None
    for day in range(1, launch21.STAGES["formal"][1] + 1):
        old_debt = {p["id"]: p.get("rentDebt", 0) for p in w["people"]}
        previous = w.get("materials", 0) - w.get("rawUsed42", 0)
        last_end = max(w.get("majorEnds", {}).values(), default=-shocks.COOLDOWN_DAYS)
        previous_market = w.get("market")
        expiring = {p["id"]: p.get("loan", 0) for p in w["people"] if p["tool"] == 1}
        engine.advance(w)
        if revised:
            yesterday = (
                {k: previous_market[k] for k in ("supply", "demand")}
                if previous_market else None
            )
            if w["previousFood43"] != yesterday:
                raise ValueError(f"昨日供需传递异常 {seed}/{day}")
        for e in w["evidence"]:
            if e["kind"] == "choice" and e["slot"] == "work":
                if any(k.startswith("job") for k in e["menu"]):
                    totals["职业菜单"] += 1
                    totals["含农业菜单"] += int(not farms.isdisjoint(e["menu"]))
                if e["pick"] == "crew":
                    totals["设备与招工选择"] += 1
                    totals["其中未开岗"] += int(not w["people"][e["actor"]].get("posted"))
        for payer, recipient, amount, label in w["ledger"]:
            if label == "偿还设备款" and payer in expiring:
                expiring[payer] -= amount
            if label in (
                "税费", "高额结余调节", "自住房维护费", "晚市首份补差",
                "房租", "补交欠租", "公共返还", "基本保障", "缺粮救济",
            ):
                totals[label] += amount
            if payer is None:
                totals["公共流向居民"] += amount
            if recipient is None:
                totals["居民流向公共"] += amount
        for _, actor, _, detail, _ in w["events"]:
            if "作坊正常结束" in detail:
                totals["正常退役"] += 1
            elif not revised and "作坊清算" in detail and expiring.get(actor) == 0:
                totals["清算中正常到期"] += 1
        if w["rawCarry42"] + w["rawExpired42"] != previous or not (
            0 <= w["rawUsed42"] <= w["materials"]
        ):
            raise ValueError(f"原料不守恒 {seed}/{day}")
        major = {
            name
            for name, end in w.get("majorEnds", {}).items()
            if end >= day and name in shocks.MAJOR
        }
        if len(major) > 1:
            raise ValueError(f"重大灾害叠加 {seed}/{day}")
        event = w.get("shock") or {}
        if event.get("name") in shocks.MAJOR and event["start"] == day:
            if day <= last_end + shocks.COOLDOWN_DAYS:
                raise ValueError(f"重大灾害冷却未结束 {seed}/{day}")
            totals["重大灾害"] += 1
        st = engine.stats(w)
        totals["完整日"] += 1
        totals["成年负净资产人日"] += st["negativeNet"]
        totals["幸福均值之和"] += st["happy"]
        totals["改革生效日数"] += int(shocks.active(w, "reform"))
        totals["保障筹资总额"] += sum(
            amt for _, _, amt, why in w["ledger"] if why == "保障筹资"
        )
        totals["累进附加税总额"] += sum(
            amt for _, _, amt, why in w["ledger"] if why == "累进附加税"
        )
        totals["购置设备次数"] += sum(
            1 for _, _, _, why in w["ledger"] if why == "购置设备"
        )
        totals["作坊清算次数"] += st["failures"]
        totals["雇主日合计"] += st["activeBoss"]
        totals["雇佣合约日合计"] += st["contracts"]
        totals["食材供给"] += w["market"]["supply"]
        totals["食材报损"] += w["market"]["waste"]
        for s, row in w["industry"].items():
            for fld in ("supply", "private", "public", "unused"):
                sectors[s][fld] += row.get(fld, 0)
        for p in w["people"]:
            if p.get("deathDay") == day:
                first_loss = first_loss or day
                deaths[p["deathCause"]] += 1
            if p["alive"] and p["born"] < day:
                if sum(p["minutes"].values()) != 1440:
                    raise ValueError(f"日程不守恒 {seed}/{day}/{p['id']}")
                totals["居民日"] += 1
                totals["零餐人日"] += int(p["meals"] == 0)
                totals["最长连续零餐"] = max(totals["最长连续零餐"], p.get("fastDays", 0))
                totals["连续零餐至少三天人日"] += int(p.get("fastDays", 0) >= 3)
                debt = p.get("rentDebt", 0)
                old = old_debt[p["id"]]
                totals["成年居民日"] += int(p["age"] >= 18)
                totals["欠租人日"] += int(debt > 0)
                totals["欠租增加人日"] += int(debt > old)
                totals["新增欠租金额"] += max(0, debt - old)
                totals["欠租减少金额"] += max(0, old - debt)
                totals["欠租且零餐人日"] += int(debt > 0 and p["meals"] == 0)
                totals["临时住所人日"] += int(bool(p.get("shelter")))
                totals["救治人日"] += int("careDeadline" in p)
    totals["期末欠租"] = sum(p.get("rentDebt", 0) for p in w["people"])
    if (
        totals["新增欠租金额"] - totals["补交欠租"] != totals["期末欠租"]
        or totals["欠租减少金额"] != totals["补交欠租"]
    ):
        raise ValueError(f"欠租余额与还款不符 {seed}")
    totals["公共净流向居民"] = totals["公共流向居民"] - totals["居民流向公共"]
    final = engine.stats(w)
    fill = {
        s: round((c["private"] + c["public"]) / max(1, c["supply"]), 3)
        for s, c in sorted(sectors.items())
    }
    happiness = totals.pop("幸福均值之和") / totals["完整日"]
    return {
        "seed": seed,
        "balance43": revised,
        "survivingFounders": sum(p["alive"] for p in w["people"][:100]),
        "firstLoss": first_loss,
        "deaths": dict(deaths),
        "final": {
            "population": final["population"],
            "children": final["children"],
            "couples": final["couples"],
            "homes": final["homes"],
            "assets": final["assets"],
            "activeBoss": final["activeBoss"],
            "contracts": final["contracts"],
            "gini": final["gini"],
            "top": final["top"],
            "netMedian": final["netMedian"],
            "negativeNet": final["negativeNet"],
            "happy": final["happy"],
        },
        "totals": dict(totals),
        "foodWasteRate": round(
            totals["食材报损"] / max(1, totals["食材供给"]), 4
        ),
        "zeroMealRate": round(totals["零餐人日"] / max(1, totals["居民日"]), 6),
        "meanDailyHappiness": round(happiness, 2),
        "firmFailureRate": round(
            (totals["作坊清算次数"] - totals["清算中正常到期"]) / max(1, totals["购置设备次数"]), 4
        ),
        "sectorFillRates": fill,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stress",
        action="store_true",
        help="Compare balance42 and balance43 over 1080 days on both seeds",
    )
    args = parser.parse_args()
    seeds = launch21.STAGES["formal"][0]
    result = {
        "mode": "local-only",
        "modelRequests": 0,
        "costCNY": 0,
        "replay": [
            launch41.offline(seed, balanced=True, revised43=True) for seed in seeds
        ],
    }
    if args.stress:
        with ProcessPoolExecutor(max_workers=2 * len(seeds)) as pool:
            jobs = [
                pool.submit(stress, seed, revised=flag)
                for seed in seeds
                for flag in (False, True)
            ]
            result["stress"] = [job.result() for job in jobs]
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
