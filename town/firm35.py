"""One-day firm quotes. The owner must authorize every discretionary transaction."""

import random
from collections import Counter

from .shocks import active


def offer(world, ready, reserved):
    """Match at most one offer per firm after binding contracts have been honored."""
    firms = [
        p
        for p in ready
        if p["tool"]
        and not p.get("careShift42")
        and p["care"] < 6
        and p["worker"] is None
        and not p["staff"]
        and not reserved.get(p["id"])
    ]
    offers = {}
    if active(world, "merger"):
        bidders = sorted(firms, key=lambda p: -p["cash"])
        for seller in sorted(firms, key=lambda p: p["cash"]):
            if (
                seller["id"] in offers
                or seller.get("lines")
                or (seller["cash"] >= 78 and not seller["loss"])
            ):
                continue
            price = max(20, round(seller["basis"] * seller["tool"] / 240))
            loan = seller.get("loan", 0)
            if seller["cash"] + price < loan + 4:
                continue
            buyer = next(
                (
                    p
                    for p in bidders
                    if p is not seller
                    and p["id"] not in offers
                    and p["tool"] > 15
                    and p["cash"] >= price + 70
                    and p.get("lines", 0) < 3
                ),
                None,
            )
            if buyer is None:
                continue
            terms = {
                "买方": buyer["id"],
                "卖方": seller["id"],
                "成交价": price,
                "卖方还贷": loan,
                "转移库存": seller["stock"],
                "条件": "双方确认，卖方未选招聘，购房后买方付款须余70币，卖方收款后清贷且须余4币。出售整间作坊及库存，买方增加一条生产线。",
            }
            for actor, side, peer in ((buyer, "收购", seller), (seller, "出售", buyer)):
                offers[actor["id"]] = {
                    **terms,
                    "行动": side,
                    "对方": f"{peer['name']}#{peer['id']}",
                }
    if active(world, "innovation"):
        rng = random.Random(f"{world['seed']}/firms/{world['day']}")
        diffusion = sum(bool(p.get("upgraded")) for p in firms) / max(1, len(firms))
        for p in firms:
            if (
                p["id"] not in offers
                and not p.get("upgraded")
                and p["cash"] >= 62
                and rng.random() < 0.2 + 0.55 * diffusion
            ):
                offers[p["id"]] = {
                    "行动": "升级",
                    "成交价": 24,
                    "条件": "购房后仍有62币才付24币，产能增加，减少新招岗位，扩散后可能淘汰旧职业。",
                }
                if world["cfg"].get("balance42"):
                    from . import policy42

                    offers[p["id"]]["条件"] = (
                        "购房后仍有62币才付24币，产能增加，减少新招岗位。"
                        + policy42.technology(world)
                    )
    if offers:
        world["firmOffers35"] = offers


def settle(world, transfer, note):
    from . import institutions

    offers = world.pop("firmOffers35", {})
    if not offers:
        return
    choices = {
        e["actor"]: e
        for e in world["evidence"]
        if e["kind"] == "choice" and e["slot"] == "work"
    }
    accepted = set()
    for actor, quote in offers.items():
        choice = choices.get(actor)
        if choice and choice["extras"].get("asset") == quote["行动"]:
            accepted.add(actor)
            choice["assetResult"] = "未成交，对方未确认或支付条件不符"
    for actor in sorted(accepted):
        quote = offers[actor]
        p = world["people"][actor]
        if quote["行动"] == "升级" and p["cash"] >= 62:
            institutions.upgrade(world, p, transfer, note)
            choices[actor]["assetResult"] = "已升级"
        if quote["行动"] != "收购":
            continue
        seller = quote["卖方"]
        if seller not in accepted or choices[seller]["pick"] == "crew":
            continue
        q = world["people"][seller]
        price = quote["成交价"]
        if p["cash"] >= price + 70 and q["cash"] + price >= q.get("loan", 0) + 4:
            institutions.takeover(world, p, q, price, transfer, note)
            choices[actor]["assetResult"] = "已收购"
            choices[seller]["assetResult"] = "已出售"


def verify(world, log):
    """Reconcile all payments against the actual terms shown to both parties."""
    accepted = {}
    for key, row in log.items():
        if not key.endswith("/work"):
            continue
        actor = int(key.split("/")[-2])
        for check in row.get("confirmation33", {}).get("checks", []):
            if check["field"] == "asset" and check["decision"] == "确认":
                accepted[actor] = check["terms"]["作坊报价"]
    results = {
        e["actor"]: e["assetResult"]
        for e in world["evidence"]
        if e["kind"] == "choice" and "assetResult" in e
    }
    if results.keys() != accepted.keys():
        raise ValueError("作坊授权与回执对象不同")
    expected = Counter()
    for event in world["evidence"]:
        if event["kind"] != "choice" or not event.get("assetResult"):
            continue
        actor = event["actor"]
        quote = accepted.get(actor)
        if not quote or quote["行动"] != event["extras"]["asset"]:
            raise ValueError("作坊交易缺少本人授权")
        result = event["assetResult"]
        if result == "已升级":
            if quote["行动"] != "升级" or quote["成交价"] != 24:
                raise ValueError("升级报价不符")
            expected[actor, None, 24, "自动化升级"] += 1
        elif result == "已出售":
            if quote["行动"] != "出售" or results.get(quote["买方"]) != "已收购":
                raise ValueError("出售缺少对应收购")
        elif result == "已收购":
            seller = quote["卖方"]
            other = accepted.get(seller, {})
            if (
                quote["行动"] != "收购"
                or actor != quote["买方"]
                or results.get(seller) != "已出售"
                or other.get("行动") != "出售"
                or any(
                    quote[k] != other.get(k)
                    for k in ("买方", "卖方", "成交价", "卖方还贷", "转移库存")
                )
            ):
                raise ValueError("并购双方未确认同一报价")
            expected[actor, seller, quote["成交价"], "作坊收购"] += 1
            if quote["卖方还贷"]:
                expected[seller, None, quote["卖方还贷"], "清偿设备款"] += 1
    actual = Counter(
        tuple(x)
        for x in world["ledger"]
        if x[3] in ("作坊收购", "清偿设备款", "自动化升级")
    )
    if expected != actual:
        raise ValueError("作坊实付账目和授权不符")
    net = Counter()
    for payer, recipient, amount, _ in actual.elements():
        net[payer] -= amount
        net[recipient] += amount
    for actor, result in results.items():
        receipt = log[f"{world['seed']}/{world['day']}/{actor}/work"]["receipt"]
        if (
            receipt.get("作坊交易") != result
            or receipt.get("作坊交易净收支") != net[actor]
        ):
            raise ValueError("作坊回执与实际交易不符")
