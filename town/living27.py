"""0.27 candidate. All transfers use the same closed cash ledger."""

import random

from . import engine, industry

EFFECTS = {
    "日用品": "减轻1点健康负担",
    "外卖": "须自备食材，心情刺激+5",
    "演出": "心情刺激+8",
    "床垫": "90天睡眠每小时多恢复1点精力",
    "技能课": "占用60分钟，增加技能",
    "提效服务": "下次实际开工增加一批潜在产出，仍受体力和原料限制",
    "住宅维护": "14天睡眠每小时多恢复1点精力",
    "诊疗": "缩短剩余病休1天，减轻健康负担",
}


def distribute(w, adults):
    # Withhold a reserve, then pay targeted relief before a participation dividend.
    reserve = w.get("subsidy", 0)
    eligible = [p for p in adults if not p.get("away")]
    rng = random.Random(f"relief/{w['seed']}/{w['day']}")
    rng.shuffle(eligible)
    for p in sorted(eligible, key=lambda p: p["cash"]):
        need = max(0, w["price"] - p["cash"]) if not p["saved_food"] else 0
        grant = min(need, max(0, w["fund"] - reserve))
        engine.transfer(w, None, p, grant, "缺粮救济")
    participants = [
        p for p in eligible if p["minutes"].get("工作") or p["minutes"].get("照护")
    ]
    floor = (
        6 * sum(p["alive"] for p in w["people"])
        if w["cfg"].get("balance43")
        else 4 * len(adults)
    )
    surplus = max(0, w["fund"] - reserve - floor)
    if w["cfg"].get("equalRebate27"):
        payment = min(3 * w["price"], surplus // max(1, len(eligible)))
        for p in eligible:
            engine.transfer(w, None, p, payment, "公共返还")
        return
    minutes = [
        min(480, p["minutes"].get("工作", 0) + p["minutes"].get("照护", 0))
        for p in participants
    ]
    total = sum(minutes)
    for p, weight in zip(participants, minutes):
        engine.transfer(
            w, None, p, min(3 * w["price"], surplus * weight // total), "劳动与照护分红"
        )


def rent(w, p, due):
    old = p.get("rentDebt", 0)
    due = min(due, 1) if p.get("shelter") else due
    p["rent"] = min(p["cash"], due)
    engine.transfer(w, p, None, p["rent"], "房租")
    repayment = min(old, max(0, p["cash"] - w["price"]), 3)
    if w["cfg"].get("crisis29") and "housing" in w.get("regimes", {}):
        repayment = 0
    engine.transfer(w, p, None, repayment, "补交欠租")
    debt = old + due - p["rent"] - repayment
    p["rentDebt"] = debt
    p["shelter"] = not p.get("home") and (
        debt >= 9 or (p.get("shelter", False) and debt > 0)
    )
    p["sleepQuality"] = 0.7 if p["shelter"] else 0.9 if debt else 1
    if p["minutes"].get("通勤") and not p.get("travelPass"):
        engine.transfer(w, p, None, min(1, p["cash"]), "交通")


def treat(w, p):
    if p.get("sick_until", 0) > w["day"]:
        p["sick_until"] -= 1
    p["strain"] = max(0, p.get("strain", 0) - 2)
    p["treated"] = w["day"]


def health(w, p):
    strain = p.get("strain", 0)
    sleep = p["minutes"].get("睡眠", 0)
    strain += int(p["meals"] < 2) + int(sleep < 360)
    strain -= int(p["meals"] >= 2 and sleep >= 450)
    strain -= int(p.get("restUntil") == w["day"] and sleep >= 420)
    p["strain"] = max(0, min(8, strain))
    if (
        p["strain"] >= 5
        and not p["sick"]
        and not p.get("incubating")
        and p.get("treated") != w["day"]
    ):
        p["restUntil"] = w["day"] + 1
    p["capacity26"] = round(max(0.1, p["capacity26"] * (1 - 0.04 * p["strain"])), 6)


def public_orders(w, people, rng):
    balanced = w["cfg"].get("balance42")
    if balanced:
        # Earlier adult enrolments may already have used a public education unit.
        w.setdefault("benefits", [])
    else:
        w["benefits"] = []
    residents = [p for p in people if not p.get("away") and (not balanced or p["alive"])]
    rng.shuffle(residents)
    balanced43 = w["cfg"].get("balance43")
    transit_cap = max(2, len(residents) // 12) if balanced43 else None
    transit_used = 0
    for sector in ("医疗", "住房", "运输", "照护", "能源", "教育"):
        queue = residents
        if sector == "医疗" and w["cfg"].get("crisis29"):
            queue = sorted(residents, key=lambda p: p.get("careDeadline", float("inf")))
        for p in queue:
            if not w["services"].get(sector):
                break
            reserve = len(people)
            if balanced43 and sector != "能源":
                from . import policy43

                reserve += policy43.unspent_subsidy(w)
            if w["fund"] < reserve + industry.PRICES[sector]:
                break
            if sector == "医疗":
                needed = p.get("treated") != w["day"] and (
                    p.get("sick_until", 0) > w["day"]
                    or p.get("strain", 0) >= 3
                    or "careDeadline" in p
                )
            elif sector == "住房":
                needed = p.get("rentDebt") and not p.get("repairs")
            elif sector == "运输":
                if balanced43:
                    if transit_used >= transit_cap:
                        break
                    commute = p["minutes"].get("通勤", 0)
                    needed = (
                        commute > 0
                        and p["cash"] < 20
                        and p["age"] >= 18
                        and (
                            commute >= 30
                            or p.get("outer")
                            or p["cash"] < w["price"] + 4
                        )
                    )
                else:
                    needed = (
                        p["minutes"].get("通勤")
                        and 0 < p["cash"] < 20
                        and p["age"] >= 18
                    )
            elif sector == "能源":
                needed = (
                    w.get("procurement", 0) > w["filledOrders"] and p["energy"] <= 80
                )
            elif sector == "照护":
                needed = p["care"] and p["energy"] <= 90
            else:
                needed = p["age"] < 18 and p["minutes"].get("学习") and p["skill"] < 30
            if not needed or not industry.deliver(
                w, sector, None, industry.PUBLIC[sector], recipient=p if balanced else None
            ):
                continue
            if sector == "医疗":
                treat(w, p)
            elif sector == "住房":
                p["repairs"] = 14
            elif sector == "运输":
                # A round-trip pass offsets one coin and restores commute fatigue.
                p["travelPass"] = True
                p["energy"] = min(100, p["energy"] + 3)
                transit_used += 1
            elif sector == "能源":
                p["energy"] += 5
                w["filledOrders"] += 1
            elif sector == "照护":
                p["energy"] += 10
            else:
                from . import economy

                economy.learn(p, 0.01 * p.get("capacity26", 1), None)
            w["benefits"].append([sector, p["id"]])
