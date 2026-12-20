"""Optional, standing family agreements for the rules-only economy."""

from .economy import SERVINGS_PER_UNIT


def contribute(w, original, guardians, child, transfer):
    if child["saved_food"] >= SERVINGS_PER_UNIT:
        return
    gap = w["price"] - child["cash"]
    if gap <= 0:
        return
    local = [p for p in guardians if p["age"] >= 18 and not p.get("away")]
    payers = local or [original]
    # At most one quoted pack. Settle a single ledger entry per contributor.
    reserve = 2 if w["cfg"].get("balance43") else 0
    due = {p["id"]: 0 for p in payers}
    for _ in range(gap):
        payer = max(payers, key=lambda p: (p["cash"] - due[p["id"]], p is original))
        if payer["cash"] - due[payer["id"]] <= reserve:
            break
        due[payer["id"]] += 1
    for p in payers:
        amount = due[p["id"]]
        if amount:
            transfer(w, p, child, amount, "抚养")
            if p is not original:
                w["other_support"] += amount
            p["reasoning"].append(f"为{child['name']}补足食物款 {amount} 币")


def supper(shoppers, rng):
    """Move only available portions. Every donor keeps at least one serving."""
    by_id = {p["id"]: p for p in shoppers}
    opening = {i: p["pantry"] for i, p in by_id.items()}
    given = {i: 0 for i in by_id}
    count = 0
    for target in range(1, SERVINGS_PER_UNIT + 1):
        queue = [p for p in shoppers if p["pantry"] == target - 1]
        rng.shuffle(queue)
        for p in queue:
            if p["age"] < 18:
                ids = p["parents"]
            else:
                partner = by_id.get(p["partner"])
                ids = (
                    [partner["id"]] if partner and partner["partner"] == p["id"] else []
                )
            donors = []
            for i in ids:
                q = by_id.get(i)
                if (
                    q
                    and q["age"] >= 18
                    and q["pantry"] >= target + 1
                    and given[i] < opening[i]
                ):
                    donors.append(q)
            if not donors:
                continue
            rng.shuffle(donors)
            q = max(donors, key=lambda d: d["pantry"])
            given[q["id"]] += 1
            q["pantry"] -= 1
            p["pantry"] += 1
            count += 1
            q["reasoning"].append(f"晚市分给{p['name']}一餐")
            p["reasoning"].append(f"晚市收到{q['name']}一餐")
    for p in shoppers:
        p["meal_given"] = given[p["id"]]
        p["meal_received"] = p["pantry"] - opening[p["id"]] + p["meal_given"]
    if sum(opening.values()) != sum(p["pantry"] for p in shoppers):
        raise ValueError("分餐前后食物总量改变")
    return count


def recover(w, people, discarded, rng, transfer):
    """Use only packs already removed as waste. Cost one coin per pack."""
    applicants = [
        p
        for p in people
        if p.get("ordering") and not p.get("away") and not p["pantry"] and not p["food"]
    ]
    rng.shuffle(applicants)
    rng.shuffle(discarded)
    percent = w["cfg"].get("recovery_percent", 100)
    if type(percent) is not int or not 0 <= percent <= 100:
        raise ValueError("余货可回收比例必须为 0 至 100 之间的整数")
    usable = len(discarded) * percent // 100
    count = min(len(applicants), usable, w["fund"])
    for p, supplier in zip(applicants[:count], discarded[:count], strict=True):
        transfer(w, None, supplier, 1, "余货回收处理费")
        supplier["sales"] += 1
        p["food"] += 1
        p["recovered_pack"] = True
        p["reasoning"].append("晚市抽签领到一份未售余货，折三餐")
    return count
