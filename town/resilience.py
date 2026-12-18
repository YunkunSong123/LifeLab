"""Optional mechanisms. Indices are simulation assumptions, not clinical scales."""

from . import economy

SHELF_DAYS = 3
STORAGE_FEE = 1
HANDLING_FEE = 1


def expire(w):
    """Lots are usable at the next three evening markets, never on intake day."""
    lots = w.get("reserve_lots", [])
    live = [lot for lot in lots if w["day"] - lot[0] <= SHELF_DAYS]
    before = sum(n for _, n in lots)
    w["reserve_lots"] = live
    return before, before - sum(n for _, n in live)


def target_stock(history):
    """Three nights of the recent unmet need, rounded up to whole packs."""
    recent = history[-14:]
    if not recent:
        return 0
    return (sum(recent) * SHELF_DAYS + len(recent) - 1) // len(recent)


def distribute(w, people, discarded, rng, transfer):
    before, expired = expire(w)
    lots = w["reserve_lots"]
    applicants = [
        p
        for p in people
        if p.get("ordering") and not p.get("away") and not p["pantry"] and not p["food"]
    ]
    rng.shuffle(applicants)
    rng.shuffle(discarded)
    percent = w["cfg"].get("recovery_percent", 100)
    if type(percent) is not int or not 0 <= percent <= 100:
        raise ValueError("回收比例必须为 0 到 100 的整数")
    usable = len(discarded) * percent // 100
    released = min(before - expired, len(applicants))
    remaining = released
    while remaining:
        take = min(remaining, lots[0][1])
        remaining -= take
        lots[0][1] -= take
        if not lots[0][1]:
            lots.pop(0)
    fresh = min(len(applicants) - released, usable, w["fund"] // HANDLING_FEE)
    out = released + fresh
    for i, p in enumerate(applicants[:out]):
        p["food"] += 1
        p["recovered_pack"] = True
        p["from_reserve"] = i < released
        source = "跨日储备" if i < released else "当日回收"
        p["reasoning"].append(f"从{source}领取一份，折三餐")

    def pay(supplier, amount, label):
        transfer(w, None, supplier, amount, label)
        supplier["sales"] += amount

    for supplier in discarded[:fresh]:
        pay(supplier, HANDLING_FEE, "余货回收处理费")
    balance = before - expired - released
    limit = w["cfg"].get("reserve_capacity", 0)
    if type(limit) is not int or not 0 <= limit <= 200:
        raise ValueError("储备上限须为 0 到 200 的整数")
    capacity = min(limit or w["initial"], w["initial"])
    if w["cfg"].get("adaptive_reserve"):
        history = w.get("food_shortfalls", [])
        target = min(capacity, target_stock(history))
        # The market that just closed can only inform the next evening.
        gap = max(0, len(applicants) - usable)
        w["food_shortfalls"] = (history + [gap])[-14:]
    else:
        target = capacity
    room = max(0, target - balance)
    stored = min(usable - fresh, room, w["fund"] // (STORAGE_FEE + HANDLING_FEE))
    for supplier in discarded[fresh : fresh + stored]:
        pay(supplier, HANDLING_FEE, "余货回收处理费")
        pay(supplier, STORAGE_FEE, "入库保鲜费")
    if stored:
        lots.append([w["day"], stored])
    closing = sum(n for _, n in lots)
    if not (0 <= closing <= w["initial"] and closing == balance + stored):
        raise ValueError("公共储备出入库不平")
    return dict(
        **({"reserveTarget": target} if w["cfg"].get("adaptive_reserve") else {}),
        reserveOpen=before,
        reserveExpired=expired,
        reserveStored=stored,
        reserveReleased=released,
        reserveClose=closing,
        storageCost=stored * STORAGE_FEE,
        freshPacks=fresh,
        recovered=out,
        recoveryCost=(fresh + stored) * HANDLING_FEE,
        eligible=len(applicants),
        unserved=len(applicants) - out,
    )


def begin(w, p):
    p.pop("from_reserve", None)
    for key in (
        "guardian_hours",
        "care_provider",
        "care_kind",
        "care_minutes",
        "school_minutes",
        "growth_gain",
        "health_load",
    ):
        p.pop(key, None)
    if w["cfg"].get("nutrition_health"):
        p["health_load"] = (100 - p.get("nutrition_health", 100)) / 100
    else:
        p.pop("nutrition_health", None)
        p.pop("nutrition_week", None)
    if w["cfg"].get("child_growth") and p["age"] < 18:
        p.update(care_kind="未覆盖", care_minutes=0, school_minutes=0, guardian_hours=0)
    elif not w["cfg"].get("child_growth"):
        p.pop("support_window", None)


def settle_health(p):
    meals = (p.get("nutrition_week", []) + [min(3, p["meals"])])[-7:]
    p["nutrition_week"] = meals
    value = p.get("nutrition_health", 100)
    if len(meals) == 7:
        # At two meals per day the index holds, below it declines, above it recovers.
        value = min(100, max(0, value + 2 * (sum(meals) / 7 - 2)))
    p["nutrition_health"] = round(value, 6)


def learning_gain(p, title, minutes, gain):
    """One lesson produces one skill increment, even during school closures."""
    if title in ("在校学习", "居家学习"):
        p["school_minutes"] += minutes
        gain = 0.005 * minutes / 360
        if title == "居家学习":
            gain *= 0.5
    prior = p.get("readiness", 100) / 100
    return gain * (0.5 + 0.5 * prior)


def settle_child(w, p):
    if p.get("guardian_hours"):
        provider = w["people"][p["care_provider"]]
        scheduled = provider["care"] * 60
        actual = provider["minutes"].get("照护", 0)
        if actual != scheduled:
            raise ValueError("家庭照护未按分配完成")
        p["care_minutes"] = p["guardian_hours"] * 60
    elif p.get("care_kind") in ("公共托育", "付费托育"):
        p["care_minutes"] = sum(
            end - start
            for start, end, title, _, cat in p["plan"]
            if cat == "照护" and title == p["care_kind"]
        )
    need = 240 if p["age"] < 6 else 60
    if w["school_closed"] or p.get("sick"):
        need = 240 if p["age"] < 12 else 120
    coverage = min(1, p["care_minutes"] / need)
    food = min(3, p["meals"]) / 3
    observed = 50 * (coverage + food)
    window = (p.get("support_window", []) + [observed])[-28:]
    p["support_window"] = window
    p["readiness"] = round(sum(window) / len(window), 4)
    p["education_total"] = p.get("education_total", 0) + p["school_minutes"]
    p["care_total"] = p.get("care_total", 0) + p["care_minutes"]
    p["development_days"] = p.get("development_days", 0) + 1
    if p["age"] < 6:
        # Incidental early learning during care, not a second scheduled class.
        before = p["general"]
        economy.learn(p, 0.001 * coverage * p["readiness"] / 100)
        p["growth_gain"] = round(p["general"] - before, 8)
