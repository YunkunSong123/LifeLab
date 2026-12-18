"""Version 0.29. Quantities are portions, days are inclusive."""

import random

from . import engine, industry, survival26

CARE_DAYS = 5
WARNING = 20


def weighted(w, ready):
    if not w.get("rationed"):
        return
    firms = [p for p in ready if p["worker"] is None and p["hours"]]
    if not firms:
        return

    random.Random(f"{w['seed']}/supply/{w['day']}").shuffle(firms)
    weights = [
        max(6, w["price"]) if industry.SECTORS[p["work"]] == "农业" else 6
        for p in firms
    ]
    total = sum(weights)
    remainders = []
    for p, weight in zip(firms, weights):
        p["raw"], fraction = divmod(w["materials"] * weight, total)
        remainders.append((fraction, p))
    left = w["materials"] - sum(p["raw"] for p in firms)
    for _, p in sorted(remainders, key=lambda row: -row[0])[:left]:
        p["raw"] += 1
    assert sum(p["raw"] for p in firms) == w["materials"]


def settle_care(w, p):
    day = w["day"]
    deadline = p.get("careDeadline")
    rested = p["minutes"].get("睡眠", 0) >= 420
    fed = p["meals"] >= 2
    if deadline and rested and fed:
        # One extra portion of recovery with rest, one with actual treatment.
        credit = 1 + int(p.get("treated") == day)
        p["mealDeficit"] = max(0, p["mealDeficit"] - credit)
    survival26.settle(p)
    if p["fastDays"] >= survival26.FAST_DAYS:
        return
    if (
        p["awakeDays"] >= survival26.SLEEPLESS_DAYS
        or p["severeDebt"] >= survival26.SEVERE_MINUTES
    ):
        p["fatal26"] = "睡眠不足"
        return
    if deadline is None:
        if p["mealDeficit"] < survival26.MEAL_DEFICIT:
            return
        deadline = p["careDeadline"] = day + CARE_DAYS
        p["careStreak"] = 0
    else:
        p["careStreak"] = p["careStreak"] + 1 if rested and fed else 0
        if p["careStreak"] >= 2 and p["mealDeficit"] < survival26.MEAL_DEFICIT:
            del p["careDeadline"], p["careStreak"]
            p["recoveredDay"] = day
            return
        if day >= deadline:
            p["fatal26"] = "饥饿"
            return
    p.pop("fatal26", None)
    p["restUntil"] = max(day + 1, p.get("restUntil", 0))


def needs_food(p):
    return p.get("mealDeficit", 0) >= WARNING or p.get("fastDays", 0) >= 7


def supper(w, shoppers, rng):
    market = w["market"]
    market.update(friendMeals=0, publicMeals=0)
    price = (market["price"] + 2) // 3
    queue = [p for p in shoppers if needs_food(p)]
    rng.shuffle(queue)
    queue.sort(
        key=lambda p: (
            p.get("careDeadline", float("inf")),
            -p.get("fastDays", 0),
            -p.get("mealDeficit", 0),
        )
    )
    donors = [
        p for p in shoppers if p.get("aid") and p["pantry"] > 3 and not needs_food(p)
    ]
    rng.shuffle(donors)
    available = {p["id"]: min(3, p["pantry"] - 3) for p in donors}
    for mode in ("亲友赠餐", "公共售餐"):
        public = mode == "公共售餐"
        for target in queue:
            if target["pantry"] >= 3:
                continue
            friends = engine.friends(w, target)
            for donor in donors:
                if donor["aid"] != mode or not available[donor["id"]]:
                    continue
                if not public and not (
                    donor["id"] in friends
                    or donor["id"] == target["partner"]
                    or donor["id"] in target["parents"]
                    or target["id"] in donor["parents"]
                ):
                    continue
                count = min(available[donor["id"]], 3 - target["pantry"])
                if public:
                    budget = max(0, w["fund"] - w.get("subsidy", 0))
                    count = min(count, budget // price)
                    if not count:
                        return
                    engine.transfer(w, None, donor, price * count, "公共购餐")
                donor["pantry"] -= count
                available[donor["id"]] -= count
                donor["meal_given"] = donor.get("meal_given", 0) + count
                target["pantry"] += count
                target["meal_received"] = target.get("meal_received", 0) + count
                for person, field in ((donor, "提供"), (target, "收到")):
                    if person.get("aidReceipt", {}).get("日") != w["day"]:
                        person["aidReceipt"] = {"日": w["day"], "提供": 0, "收到": 0}
                    person["aidReceipt"][field] += count
                market["publicMeals" if public else "friendMeals"] += count
                w["evidence"].append(
                    {
                        "kind": "mealAid",
                        "source": donor["id"],
                        "target": target["id"],
                        "mode": mode,
                        "portions": count,
                    }
                )
                if target["pantry"] >= 3:
                    break
