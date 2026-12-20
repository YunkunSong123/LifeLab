"""Real inventories, perishable services and budgeted public demand for new towns."""

import random

from . import engine

# A shift creates food OR an industry-specific deliverable, never both.
# Index by the actual 39 jobs, including logistics and energy.
SECTORS = (
    "零售",
    "零售",
    "住房",
    "餐饮",
    "制造",
    "制造",
    "运输",
    "运输",
    "运输",
    "文化",
    "技术",
    "文化",
    "零售",
    "零售",
    "文化",
    "文化",
    "文化",
    "文化",
    "农业",
    "农业",
    "农业",
    "照护",
    "医疗",
    "教育",
    "技术",
    "技术",
    "技术",
    "零售",
    "餐饮",
    "教育",
    "文化",
    "文化",
    "文化",
    "住房",
    "运输",
    "餐饮",
    "能源",
    "能源",
    "能源",
)
PRICES = {
    "制造": 18,
    "住房": 9,
    "照护": 8,
    "医疗": 9,
    "教育": 10,
    "技术": 8,
    "文化": 5,
    "能源": 12,
    "运输": 6,
    "零售": 5,
    "餐饮": 5,
}
GOODS = {
    "日用品": "零售",
    "外卖": "餐饮",
    "技能课": "教育",
    "床垫": "制造",
    "演出": "文化",
    "诊疗": "医疗",
    "提效服务": "技术",
    "住宅维护": "住房",
}
PUBLIC = {
    "运输": "交通服务",
    "住房": "公共住房维护",
    "照护": "公共照护服务",
    "医疗": "公共医疗服务",
    "零售": "市场运营",
    "能源": "新能源采购",
    "教育": "公共教育服务",
    "技术": "公共信息服务",
    "文化": "公共文体服务",
}


def start(w):
    w["services"] = {}
    w["industry"] = {}
    w["foodAudit"] = {
        "opening": sum(p["stock"] for p in w["people"]),
        "made": 0,
        "retired": 0,
    }
    w["fiscalOpen"] = w["fund"]


def production(w, owner, made):
    sector = SECTORS[owner["work"]]
    if w["cfg"].get("balance42") and w.get("rationed"):
        # Count completed units after the owner's cash limit, not paper quotas.
        w["rawUsed42"] += made
        if w["rawUsed42"] > w["materials"]:
            raise ValueError("实物产量超过原料总量")
    if sector == "农业":
        owner["stock"] += made
        w["foodAudit"]["made"] += made
    else:
        # Providers finishing after the market are carried to tomorrow's market.
        orders = w.setdefault("serviceOrders", {})
        if made:
            orders.setdefault(sector, []).append([owner["id"], made])


def supply(w):
    w["services"] = {}
    rng = random.Random(f"vendors/{w['seed']}/{w['day']}")
    balanced = w["cfg"].get("balance42")
    if balanced:
        from .markets42 import eligible

    for sector, lots in w.pop("serviceOrders", {}).items():
        providers = [i for i, n in lots for _ in range(n) if w["people"][i]["alive"]]
        if balanced:
            providers = [i for i in providers if eligible(w["people"][i])]
        rng.shuffle(providers)
        w["services"][sector] = providers
    w["industry"] = {
        s: {
            "supply": len(w["services"].get(s, [])),
            "private": 0,
            "public": 0,
            "unused": 0,
        }
        for s in PRICES
    }


def deliver(w, sector, buyer, label, *, recipient=None):
    price = PRICES[sector]
    if (buyer["cash"] if buyer else w["fund"]) < price:
        return False
    queue = w["services"].get(sector, [])
    customer = buyer if buyer is not None else recipient
    index = next(
        (
            j
            for j in reversed(range(len(queue)))
            if customer is None or queue[j] != customer["id"]
        ),
        None,
    )
    if index is None:
        return False
    provider = w["people"][queue.pop(index)]
    engine.transfer(w, buyer, provider, price, label)
    provider["sales"] += price
    column = "private" if buyer else "public"
    w["industry"][sector][column] += 1
    if buyer:
        from .society import remember_trade

        remember_trade(w, buyer, provider, label)
    return True


def shop(w, people):
    rng = random.Random(f"shops/{w['seed']}/{w['day']}")
    shoppers = list(people)
    rng.shuffle(shoppers)
    balanced = w["cfg"].get("balance42")
    if balanced:
        from . import markets42

        w["benefits"] = []
        for row in w["industry"].values():
            row["requests42"] = 0
    for p in shoppers:
        item = p.pop("shopping", None)
        if item not in GOODS or not p["ordering"] or p["age"] < 18:
            continue
        if p["sick"] and (not w["cfg"].get("living27") or item != "诊疗"):
            continue
        if balanced:
            if not markets42.eligible(p):
                continue
            w["industry"][GOODS[item]]["requests42"] += 1
        # Capture the cause at checkout. A later sale may change the buyer's balance.
        # A meal service cooks one existing portion; it cannot create ingredients.
        if item == "外卖" and not (p["food"] or p["pantry"]):
            if "pendingServiceReceipt" in p:
                p["pendingServiceReceipt"] = "无食材可加工"
            continue
        if balanced and item == "外卖" and not markets42.can_cook(w, p):
            p["pendingServiceReceipt"] = "食材需预留给到期赠餐承诺"
            continue
        price = PRICES[GOODS[item]]
        subsidized = False
        if balanced and item == "技能课":
            from . import policy42

            subsidized = policy42.free_course(w, p)
        if subsidized:
            floor = len(people) + price
            if w["cfg"].get("balance43"):
                from . import policy43

                floor += policy43.unspent_subsidy(w)
            if w["fund"] < floor:
                p["pendingServiceReceipt"] = "公共预算不足"
                p["reasoning"].append("免费技能课未成交，公共预算不足")
                continue
            if not deliver(w, "教育", None, "免费技能课", recipient=p):
                p["pendingServiceReceipt"] = "无可用服务"
                p["reasoning"].append("免费技能课未成交，无可用服务")
                continue
            w["benefits"].append(["教育", p["id"]])
            p["freeCourse42"] = w["day"]
            p["newCourse"] = True
            w["schoolPlaces"] = w.get("schoolPlaces", 0) + 1
            price = 0
        elif not deliver(w, GOODS[item], p, item):
            if "pendingServiceReceipt" in p:
                p["pendingServiceReceipt"] = (
                    "结账时余额不足"
                    if p["cash"] < PRICES[GOODS[item]]
                    else "无可用服务"
                )
            p["reasoning"].append(item + "未成交，余款不足或服务已售完")
            continue
        if "pendingServiceReceipt" in p:
            p["pendingServiceReceipt"] = "成交"
        p["purchases"] = (p["purchases"] + [[w["day"], item, price]])[-8:]
        if item == "日用品":
            p["strain"] = max(0, p.get("strain", 0) - 1)
            if w["cfg"].get("balance43"):
                p["impulse"] += 2
        elif w["cfg"].get("living27") and item in ("诊疗", "提效服务", "住宅维护"):
            from . import living27

            if item == "诊疗":
                living27.treat(w, p)
            elif item == "提效服务":
                p["techCredit"] = True
            else:
                p["repairs"] = 14
        elif item == "技能课":
            p["study"] = 1
        elif item == "演出" and w["cfg"].get("daily40"):
            p["show40"] = True
        elif item == "床垫":
            p["bed"] = 30 if w["cfg"].get("balance43") else 90
        elif item == "诊疗":
            p["energy"] = min(100, p["energy"] + 8)
        elif item == "提效服务":
            p["assisted"] = w["day"] + 1
        elif item == "住宅维护":
            p["bed"] = max(p["bed"], 14)
        else:
            p["impulse"] += 8 if item == "演出" else 5
    n = len(people)
    kids = sum(p["age"] < 18 for p in people)
    # Limited public service contracts. No supplier and no cash means no purchase.
    limits = {
        "住房": n // 8,
        "运输": sum(bool(p["hours"]) for p in people) // 5,
        "照护": sum(p.get("care", 0) for p in people) // 4,
        "医疗": sum(bool(p["sick"]) for p in people),
        "零售": w["market"]["sold"] // 5,
        "能源": w.get("procurement", 0),
        "教育": kids // 5,
        "技术": n // 12,
        "文化": n // 14,
    }
    if w["cfg"].get("living27"):
        from . import living27

        living27.public_orders(w, shoppers, rng)
        if balanced:
            markets42.support(w, shoppers, rng)
        sectors = []
    else:
        sectors = list(PUBLIC)
    rng.shuffle(sectors)
    budget = max(0, w["fund"] - n)
    while sectors:
        for key in sectors.copy():
            if (
                not limits[key]
                or PRICES[key] > budget
                or not deliver(w, key, None, PUBLIC[key])
            ):
                sectors.remove(key)
                continue
            budget -= PRICES[key]
            limits[key] -= 1
            if key == "能源":
                w["filledOrders"] += 1
    for key, row in w["industry"].items():
        row["unused"] = len(w["services"].get(key, []))
        if row["supply"] != row["private"] + row["public"] + row["unused"]:
            raise ValueError("服务供需不平")
    for key, row in w["industry"].items():
        rates = w.setdefault("fillRates", {})
        if balanced and not row["supply"]:
            continue
        actual = 1 - row["unused"] / row["supply"] if row["supply"] else 1.0
        rates[key] = round(0.75 * rates.get(key, 0.5) + 0.25 * actual, 4)
    w.pop("services")
    m = w["market"]
    w["industry"]["农业"] = {
        "supply": m["supply"],
        "private": m["sold"] + m["ownUse"],
        "public": m.get("freshPacks", m.get("recovered", 0))
        + m.get("reserveStored", 0),
        "unused": m["waste"],
        "carry": sum(p["stock"] for p in people),
    }


def audit(w):
    m = w["market"]
    a = w["foodAudit"]
    a["closing"] = sum(p["stock"] for p in w["people"])
    a["issued"] = (
        m["sold"]
        + m["ownUse"]
        + m.get("freshPacks", m.get("recovered", 0))
        + m.get("reserveStored", 0)
    )
    a["discarded"] = m["waste"]
    if (
        a["opening"] + a["made"]
        != a["closing"] + a["issued"] + a["discarded"] + a["retired"]
    ):
        raise ValueError("生产与实物库存不平")
    if sum(p["food"] for p in w["people"] if p["alive"] and p["born"] < w["day"]) != m[
        "sold"
    ] + m["ownUse"] + m.get("recovered", 0):
        raise ValueError("未入账餐食")
    if w["cfg"].get("living27"):
        from collections import Counter

        beneficiaries = Counter(sector for sector, _ in w["benefits"])
        if any(
            row["public"] != beneficiaries[s]
            for s, row in w["industry"].items()
            if s != "农业"
        ):
            raise ValueError("公共采购与受益记录不符")
        if w["cfg"].get("balance42"):
            from . import markets42

            markets42.audit(w)
    incoming = sum(amount for a, b, amount, _ in w["ledger"] if b is None)
    outgoing = sum(amount for a, b, amount, _ in w["ledger"] if a is None)
    if w["fiscalOpen"] + incoming - outgoing != w["fund"]:
        raise ValueError("公共收支不平")
    w["fiscal"] = {
        "opening": w["fiscalOpen"],
        "receipts": incoming,
        "outgoings": outgoing,
        "rebates": sum(amount for a, b, amount, k in w["ledger"] if k == "公共返还"),
        "closing": w["fund"],
    }
