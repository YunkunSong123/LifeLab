"""Institutional rules shared by all residents. All money moves via the town ledger."""

import random

from .economy import revenue_margin
from .shocks import active

GREEN = 12


def capacity(p):
    return 2 + p.get("lines", 0)


def interrupted(p):
    return p.get("away") or p.get("pensioner")


def sector_slots(w):
    # Yesterday's unfilled orders are translated into two-unit shifts. Only
    # unfilled jobs and budgeted procurement count as additional opportunities.
    market = w.get("market", {})
    gap = max(
        0, market.get("demand", 0) - market.get("sold", 0) - market.get("ownUse", 0)
    )
    return (gap + 1) // 2 + w.get("vacancies", 0) + (w.get("procurement", 0) + 1) // 2


def carry_materials(w):
    """Return unused fresh inputs to tomorrow's pool within the same outage."""
    total = w.get("materials", 0)
    used = w.get("rawUsed42", total)
    old = w.get("rawCarry42", 0)
    if not (0 <= used <= total and 0 <= old <= total):
        raise ValueError("原料领用或隔夜结转不守恒")
    remaining = total - used
    carry = 0
    if w["rationed"] and w["regimes"]["resources"]["start"] < w["day"]:
        # Old stock is consumed first. Today's allocations never depend on
        # which firms finished first or on any forecasts of today's output.
        carry = min(remaining, total - old)
    w.update(rawCarry42=carry, rawExpired42=remaining - carry, rawUsed42=0)


def prepare(w, people, transfer, note):
    day = w["day"]
    adults = [p for p in people if p["age"] >= 18]
    n = len(adults)
    w.update(
        failures=0,
        takeovers=0,
        levies=0,
        financed=0,
        schoolPlaces=0,
        rawLost=0,
        filledOrders=0,
        procurement=0,
        greenBudget=0,
    )
    wave = active(w, "population")
    housing = active(w, "housing")
    w["house_price"] = 230 if housing else 145
    protected = w["cfg"].get("crisis29")
    departures = set()
    if protected and wave and w["regimes"]["population"]["start"] == day:
        # Cap departures among working-age adults; do not favor low resident IDs.
        workers = [p for p in adults if p["age"] < 60 and not interrupted(p)]
        candidates = [
            p["id"]
            for p in workers
            if not p["tool"]
            and max(p.get("sick_until", 0), p.get("restUntil", 0)) < day
            and not p.get("exposure")
            and not p.get("care")
            and random.Random(f"{w['seed']}/migration/{day}/{p['id']}").random()
            < (0.3 if p["cash"] < 100 else 0.12)
        ]
        random.Random(f"{w['seed']}/departures/{day}").shuffle(candidates)
        departures = set(candidates[: len(workers) // 5])
    for p in adults:
        p.update(
            raw=0,
            dominant=False,
            rent=0,
            extraCommute=0,
            pension=0,
            extraTax=0,
            newCourse=False,
            away=p.get("away_until", 0) >= day,
            rawLost=0,
        )
        if wave and p["age"] >= 60 and not p.get("pensioner"):
            p.update(pensioner=True, contract=None, tomorrow_night=False)
            note(w, p, "退出劳动力市场，开始领取公共养老金", "人口")
        if (
            wave
            and w["regimes"]["population"]["start"] == day
            and 18 <= p["age"] < 60
            and not p["tool"]
            and p.get("sick_until", 0) < day
        ):
            if protected:
                leaving = p["id"] in departures
            else:
                rng = random.Random(f"{w['seed']}/migration/{day}/{p['id']}")
                leaving = rng.random() < (0.3 if p["cash"] < 100 else 0.12)
            if leaving:
                p.update(
                    away=True, away_until=day + 13, contract=None, tomorrow_night=False
                )
                note(w, p, "外出务工 14 天，食宿由外地供给，暂离本地市场", "人口")
        if p.get("loan", 0):
            due = min(p["loan"], 18 if active(w, "credit") else 3)
            reserve = 12
            if w["cfg"].get("balance43"):
                reserve = max(reserve, w["price"] + 5)
            if protected and active(w, "credit"):
                reserve = max(reserve, w["price"] + 5)
                # Defer the unaffordable installment, keeping principal outstanding.
                due = min(due, max(0, p["cash"] - reserve))
            paid = min(due, max(0, p["cash"] - reserve))
            transfer(w, p, None, paid, "偿还设备款")
            p["loan"] -= paid
            if due:
                p["arrears"] = p.get("arrears", 0) + 1 if paid < due else 0
            else:
                p.setdefault("arrears", 0)
            limit = 5 if w["cfg"].get("balance43") else 2
            if p["arrears"] >= limit:
                close(
                    w,
                    p,
                    note,
                    f"设备款连续{limit}期拖欠"
                    if w["cfg"].get("balance43")
                    else "设备款连续两期拖欠",
                )
        if not p.get("home"):
            if housing and p["cash"] < 75 and not p.get("outer"):
                p.update(outer=True, lease=day + 13)
                note(w, p, "迁往外围，至少租住 14 天", "住房")
            if p.get("outer") and day > p["lease"] and (not housing or p["cash"] > 145):
                p["outer"] = False
                note(w, p, "外围租约到期，返回核心区", "住房")
        p["extraCommute"] = 25 if p.get("outer") else 0
    retirees = [p for p in adults if p.get("pensioner")]
    pension = min(8, w["fund"] // max(1, len(retirees)))
    for p in retirees:
        transfer(w, None, p, pension, "公共养老金")
        p["pension"] = pension
    w["shortage"] = sum(bool(interrupted(p)) for p in adults) / max(1, n)
    w["subsidy"] = min(w["fund"], n * 2) if active(w, "boom") else 0
    w["procurement"] = w["subsidy"] // 12
    w["matches"] = sector_slots(w)
    w["newSlots"] = max(
        0,
        (w["procurement"] + 1) // 2
        - sum(p["work"] is not None and p["work"] // 3 == GREEN for p in adults),
    )
    w["vacancies"] = 0
    w["rationed"] = active(w, "resources")
    if w["cfg"].get("balance42"):
        carry_materials(w)
    if w["cfg"].get("crisis29"):
        w["rawWeight"] = w["price"]
    if w["rationed"]:
        # Children also consume local food. Workers away eat off-site.
        residents = (
            sum(not p.get("away") for p in people) if w["cfg"].get("social30") else n
        )
        # Draw down a shared input reserve. Later production needs deliveries.
        if w["regimes"]["resources"]["start"] == day:
            w["reserve"] = residents * 2
        draw = min(w["reserve"], residents // 2)
        w["reserve"] -= draw
        w["materials"] = max(1, round(residents * 0.83)) + draw
        if w["cfg"].get("balance42"):
            w["materials"] += w["rawCarry42"]
    else:
        w["materials"] = 0
        w["reserve"] = 0


def close(w, p, note, reason):
    # The morning installment has already claimed funds above the living reserve.
    loss = p.get("loan", 0)
    w["badDebt"] = w.get("badDebt", 0) + loss
    w["failures"] += 1
    p.update(
        tool=0,
        lines=0,
        upgraded=False,
        loan=0,
        arrears=0,
        loss=0,
        unfilled=0,
        credit_hold=w["day"] + 14,
    )
    p.pop("cashLow43", None)
    note(w, p, f"{reason}，作坊清算，未收回设备款 {loss} 币", "经营")


def retire(w, p, note):
    """Natural end of a paid-off machine's service life without bankruptcy penalty."""
    p.update(
        tool=0,
        lines=0,
        upgraded=False,
        arrears=0,
        loss=0,
        unfilled=0,
    )
    p.pop("cashLow43", None)
    note(w, p, "设备已达使用年限，作坊正常结束", "经营")


def investment(w, p, r, transfer, note):
    price = w["cfg"]["capital"]
    if (
        p["tool"]
        or p.get("credit_hold", 0) >= w["day"]
        or p.get("sold_day") == w["day"]
    ):
        return
    loan = 0
    if p["cash"] < price + 35:
        loan = min(60, price // 2)
        if active(w, "credit") or p["cash"] < price - loan + 35:
            return
    # The machine adds one expected unit per normal shift. Avoid new capacity
    # if even expected receipts cannot cover inputs and straight-line wear.

    if revenue_margin(w, p) <= price / 120:
        return
    if not w["cfg"].get("civic") and r.random() >= (0.1 if loan else 0.22):
        return
    transfer(w, p, None, price - loan, "购置设备")
    w["financed"] = w.get("financed", 0) + loan
    p.update(basis=price, tool=120, loan=loan, loss=0)
    note(w, p, f"开设作坊，设备款分期 {loan} 币" if loan else "全款开设作坊", "经营")


def purchase_home(w, p, transfer, note):
    transfer(w, p, None, w["house_price"], "购入自住房")
    p.update(home=True, outer=False, extraCommute=0)
    note(w, p, "购入自住房，免交后续房租", "住房")


def takeover(w, buyer, seller, price, transfer, note):
    transfer(w, buyer, seller, price, "作坊收购")
    transfer(w, seller, None, seller.get("loan", 0), "清偿设备款")
    buyer["lines"] = buyer.get("lines", 0) + 1
    buyer["basis"] += price
    buyer["stock"] += seller["stock"]
    seller.update(
        tool=0,
        lines=0,
        upgraded=False,
        stock=0,
        loan=0,
        arrears=0,
        loss=0,
        sold_day=w["day"],
    )
    w["takeovers"] += 1
    w["mergers"] = w.get("mergers", 0) + 1
    note(w, buyer, f"收购{seller['name']}的作坊，增加一条生产线", "并购", seller)
    note(w, seller, f"转让作坊给{buyer['name']}，收到 {price} 币", "并购", buyer)


def upgrade(w, p, transfer, note):
    transfer(w, p, None, 24, "自动化升级")
    p["upgraded"] = True
    p["basis"] += 24
    note(w, p, "投资自动化设备，产能增加，减少新招岗位", "技术")


def business(w, ready, transfer, note):
    """Only present firms may trade capacity or adopt technology at the morning opening."""
    rng = random.Random(f"{w['seed']}/firms/{w['day']}")
    firms = [p for p in ready if p["tool"] and p["care"] < 6]
    voluntary = w["cfg"].get("social30")
    if voluntary:
        from . import firm35

        firm35.settle(w, transfer, note)
    if active(w, "merger") and not voluntary:
        bidders = sorted(firms, key=lambda p: -p["cash"])
        for seller in sorted(firms, key=lambda p: p["cash"]):
            if seller["cash"] >= 78 and not seller["loss"]:
                continue
            if seller.get("lines") or not seller["tool"]:
                continue
            price = max(20, round(seller["basis"] * seller["tool"] / 240))
            if seller["cash"] + price < seller.get("loan", 0):
                continue
            buyer = next(
                (
                    p
                    for p in bidders
                    if p is not seller
                    and p["tool"] > 15
                    and p["cash"] >= price + 70
                    and p.get("lines", 0) < 3
                ),
                None,
            )
            if not buyer:
                continue
            takeover(w, buyer, seller, price, transfer, note)
    if active(w, "innovation"):
        diffusion = sum(bool(p.get("upgraded")) for p in firms) / max(1, len(firms))
        for p in firms:
            if (
                not voluntary
                and p["tool"]
                and not p.get("upgraded")
                and p["cash"] >= 62
                and rng.random() < 0.2 + 0.55 * diffusion
            ):
                upgrade(w, p, transfer, note)
        if not w.get("retired") and sum(bool(p.get("upgraded")) for p in firms) >= max(
            2, round(len(ready) * 0.045)
        ):
            w["diffusion_day"] = w["day"] + 1
    for p in ready:
        if (
            not w["cfg"].get("social30")
            and not p.get("home")
            and p["cash"] >= w.get("house_price", 145) + 60
            and not p.get("loan")
            and (
                p.get("buyHouse") == "购房"
                if w["cfg"].get("civic")
                else rng.random() < 0.12
            )
        ):
            purchase_home(w, p, transfer, note)
    count = sum(1 + p.get("lines", 0) for p in firms if p["tool"])
    for p in firms:
        p["dominant"] = bool(
            p.get("lines") and (1 + p["lines"]) / max(1, count) >= 0.25
        )


def inputs(w, p, owner, units):
    if not w.get("rationed"):
        return units
    actual = min(units, owner.get("raw", 0))
    owner["raw"] -= actual
    p["rawLost"] += units - actual
    w["rawLost"] += units - actual
    return actual


def allocate(w, ready):
    if w["cfg"].get("crisis29") and w["cfg"].get("weighted29", True):
        from .relief29 import weighted

        return weighted(w, ready)
    if not w.get("rationed"):
        return
    firms = [p for p in ready if p["worker"] is None and p["hours"]]
    if not firms:
        return
    rng = random.Random(f"{w['seed']}/supply/{w['day']}")
    rng.shuffle(firms)
    each, extra = divmod(w["materials"], len(firms))
    for index, p in enumerate(firms):
        p["raw"] = each + int(index < extra)


def purchase(w, adults, transfer):
    target = min(w.get("procurement", 0), w["fund"] // 12)
    suppliers = [
        p
        for p in adults
        if p["work"] is not None
        and p["work"] // 3 == GREEN
        and p["stock"]
        and p["worker"] is None
    ]
    while target and suppliers:
        for p in suppliers:
            if not target:
                break
            transfer(w, None, p, 12, "新能源采购")
            p["stock"] -= 1
            p["sales"] += 12
            w["filledOrders"] += 1
            target -= 1
        suppliers = [p for p in suppliers if p["stock"]]


def settle(w, p, transfer):
    if active(w, "reform"):
        income = p["profit"] + p["paid"]
        if w["cfg"].get("balance43"):
            from .policy43 import income_tax

            surcharge = income_tax(income, reform=True) - income_tax(income)
        else:
            surcharge = max(0, income - 15) // 5 + max(0, income - 35) // 5
        extra = min(p["cash"], surcharge)
        transfer(w, p, None, extra, "累进附加税")
        p["extraTax"] = extra
        w["levies"] += extra
    if not p.get("away"):
        rent = (
            0
            if p.get("home")
            else 3
            if p.get("outer") or not active(w, "housing")
            else 10
        )
        if w["cfg"].get("living27"):
            from . import living27

            if w["cfg"].get("crisis29") and rent > 3:
                rent = min(rent, max(3, p["cash"] - w["price"] - 2))
            living27.rent(w, p, rent)
            if w["cfg"].get("balance43") and p.get("home") and p["cash"] >= 1:
                transfer(w, p, None, 1, "自住房维护费")
            return
        p["rent"] = min(p["cash"], rent)
        transfer(w, p, None, p["rent"], "房租")
        transfer(w, p, None, min(p["cash"], 1), "交通")


def metrics(w, adults):
    firms = [p for p in adults if p["tool"]]
    lines = [1 + p.get("lines", 0) for p in firms]
    return dict(
        regimes="、".join(x["name"] for x in w.get("regimes", {}).values()),
        averagePay=round(
            sum(p.get("paid", 0) for p in adults)
            / max(1, sum(p.get("paid", 0) > 0 for p in adults)),
            2,
        ),
        loans=sum(p.get("loan", 0) for p in adults),
        financed=w.get("financed", 0),
        failures=w.get("failures", 0),
        badDebt=w.get("badDebt", 0),
        rentPaid=sum(p.get("rent", 0) for p in adults),
        housingPrice=w.get("house_price", 145),
        homes=sum(bool(p.get("home")) for p in adults),
        periphery=sum(bool(p.get("outer")) for p in adults),
        materialLoss=w.get("rawLost", 0),
        reserve=w.get("reserve", 0),
        absentLabor=sum(bool(interrupted(p)) for p in adults),
        pensions=sum(p.get("pension", 0) for p in adults),
        reformTax=w.get("levies", 0),
        courses=w.get("schoolPlaces", 0),
        mergers=w.get("mergers", 0),
        lines=sum(lines),
        concentration=round(sum(x * x for x in lines) / max(1, sum(lines) ** 2), 4),
        upgrades=sum(bool(p.get("upgraded")) for p in firms),
        greenSales=w.get("filledOrders", 0),
        greenJobs=sum(
            p.get("hours", 0) > 0
            and p.get("work") is not None
            and p["work"] // 3 == GREEN
            and p.get("worker") is None
            for p in adults
        ),
        vacancies=w.get("vacancies", 0),
    )
