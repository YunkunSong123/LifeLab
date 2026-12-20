"""Food grants at checkout and targeted purchases of remaining services."""

import random

from . import economy, industry

# Service, changed field, and the same effect as a regular delivered unit.
SUPPORT = {
    "制造": ("安居床垫", "bed", 90),
    "照护": ("康复照护", "energy", 10),
    "零售": ("基本日用品", "strain", -1),
    "餐饮": ("困难家庭食材加工", "impulse", 5),
}


def eligible(p):
    return p["alive"] and p["age"] >= 18 and not p.get("away")


def reserve_food_grants(w, people, price):
    """Reserve only the unfunded part of one meal pack. Pay on delivery only."""
    budget = max(0, w["fund"] - w.get("subsidy", 0))
    candidates = []
    for p in people:
        p.pop("foodCredit42", None)
        if (
            p.get("ordering")
            and p["alive"]
            and not p.get("away")
            and not p.get("pantry")
            and not p.get("stock")
            and p["cash"] < price
        ):
            candidates.append(p)
    random.Random(f"urgent42/{w['seed']}/{w['day']}").shuffle(candidates)
    candidates.sort(
        key=lambda p: (
            "careDeadline" not in p,
            -p.get("fastDays", 0),
            -p.get("mealDeficit", 0),
            p.get("meals", 0),
        )
    )
    for p in candidates:
        shortfall = price - p["cash"]
        if shortfall <= budget:
            p["foodCredit42"] = shortfall
            budget -= shortfall


def can_cook(w, p):
    # Checkout happens before promises settle. Do not sell the last promised
    # portion a second time as the donor's dinner.
    due = sum(
        item["actor"] == p["id"]
        and item["due"] <= w["day"]
        and item["action"] == "pledgeMeal"
        and eligible(w["people"][item["peer"]])
        for item in w.get("pledges30", [])
    )
    return p.get("pantry", 0) + p.get("food", 0) * economy.SERVINGS_PER_UNIT > due


def needs(w, p, sector):
    if sector == "照护":
        # Care has no private checkout option. Prioritize poorer residents in
        # the queue, but also cover acute exhaustion after a long shift.
        exhausted = p["energy"] < 25 and p["minutes"].get("工作", 0) >= 360
        recovering = (
            p.get("sick")
            or p.get("strain", 0) >= 3
            or p["debt"] >= 600
            or "careDeadline" in p
        )
        return exhausted or (p["energy"] <= 45 and recovering)
    # Preserve the cost of one food pack when checking means. Do not reimburse
    # a prior purchase, or replace a market choice with another paid item.
    if p["cash"] >= w["price"] + industry.PRICES[sector]:
        return False
    if sector == "制造":
        return not (p.get("bed") or p.get("repairs")) and (
            p.get("shelter") or p["debt"] >= 120 or p["energy"] <= 35
        )
    if sector == "零售":
        return p.get("strain", 0) > 0 and p.get("treated") != w["day"]
    # Processing a real dinner uses the same meal as normal. The market and
    # supper stages own all portions. This service never creates a food pack.
    return (
        p.get("ordering")
        and can_cook(w, p)
        and p.get("meals", 0) < 2
        and (p.get("sick") or p.get("missed_meals") or p.get("mealDeficit", 0) >= 3)
    )


def support(w, people, rng):
    residents = [p for p in people if eligible(p)]
    # Keep the existing floor, the unspent energy appropriation and enough
    # for one next-day food grant to each adult without portions at checkout.
    food = sum(
        max(0, w["price"] - p["cash"])
        for p in residents
        if p.get("pantry", 0) <= 1 and not p.get("food")
    )
    green = max(
        0, w.get("subsidy", 0) - w.get("filledOrders", 0) * industry.PRICES["能源"]
    )
    reserve = len(people) + food + green
    budget = min(len(people), max(0, w["fund"] - reserve))
    account = w["support42"] = {
        "opening": w["fund"],
        "reserve": reserve,
        "budget": budget,
        "spent": 0,
        "orders": [],
    }
    if budget < min(industry.PRICES[s] for s in SUPPORT):
        return
    covered = {(sector, i) for sector, i in w["benefits"]}
    rng.shuffle(residents)
    residents.sort(key=lambda p: (p.get("careDeadline", float("inf")), p["cash"]))
    sectors = list(SUPPORT)
    for p in residents:
        if p["purchases"] and p["purchases"][-1][0] == w["day"]:
            continue
        rng.shuffle(sectors)
        for sector in sectors:
            price = industry.PRICES[sector]
            if (
                account["spent"] + price > budget
                or (sector, p["id"]) in covered
                or not w["services"].get(sector)
                or not needs(w, p, sector)
            ):
                continue
            label, field, delta = SUPPORT[sector]
            if sector == "制造" and w["cfg"].get("balance43"):
                delta = 30
            if not industry.deliver(w, sector, None, label, recipient=p):
                continue
            before = p.get(field, 0)
            p[field] = max(0, before + delta) if field == "strain" else before + delta
            w["benefits"].append([sector, p["id"]])
            account["spent"] += price
            account["orders"].append(
                [sector, p["id"], w["ledger"][-1][1], field, before, p[field]]
            )
            break


def audit(w):
    grants = {}
    for index, (a, b, amount, label) in enumerate(w["ledger"]):
        if label != "晚市首份补差":
            continue
        p = w["people"][b]
        requested, cash, price = p["foodRequest"]
        next_row = w["ledger"][index + 1 : index + 2]
        if (
            a is not None
            or b in grants
            or requested != 1
            or not p["food"]
            or p.get("foodCredit42") != amount
            or cash + amount != price
            or not next_row
            or next_row[0][0] != b
            or next_row[0][2:] != [price, "商品交易"]
        ):
            raise ValueError("晚市补差没有对应的首份交易")
        grants[b] = amount
    account = w["support42"]
    orders = account["orders"]
    seen = set()
    expected = []
    for sector, i, supplier, field, before, after in orders:
        label, target, delta = SUPPORT[sector]
        if sector == "制造" and w["cfg"].get("balance43"):
            delta = 30
        if (
            i in seen
            or i == supplier
            or not eligible(w["people"][i])
            or not eligible(w["people"][supplier])
            or field != target
            or after
            != (max(0, before + delta) if field == "strain" else before + delta)
            or w["benefits"].count([sector, i]) != 1
        ):
            raise ValueError("公共帮扶对象或效果不符")
        seen.add(i)
        expected.append([None, supplier, industry.PRICES[sector], label])
    labels = {label for label, _, _ in SUPPORT.values()}
    payments = [entry for entry in w["ledger"] if entry[3] in labels]
    if (
        payments != expected
        or sum(entry[2] for entry in payments) != account["spent"]
        or account["spent"] > account["budget"]
        or account["budget"] > max(0, account["opening"] - account["reserve"])
    ):
        raise ValueError("公共帮扶预算或支付不符")
    enrolled = [p for p in w["people"] if p.get("freeCourse42") == w["day"]]
    tuition = [entry for entry in w["ledger"] if entry[3] == "免费技能课"]
    if (
        len(enrolled) != len(tuition)
        or w.get("schoolPlaces", 0) != len(enrolled)
        or any(
            a is not None or amount != industry.PRICES["教育"]
            for a, _, amount, _ in tuition
        )
        or any(
            not eligible(p)
            or w["benefits"].count(["教育", p["id"]]) != 1
            or [w["day"], "技能课", 0] not in p["purchases"]
            for p in enrolled
        )
    ):
        raise ValueError("免费技能课与公共教育支出不符")
