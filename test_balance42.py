"""Regressions for specific failures found in the 513-day control."""

import json
import random
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from types import SimpleNamespace

from town import audit30, crisis29, engine, firm35, launch42, menu41, policy, policy42

PLAN = {"models": [{"model": f"offline-{i}"} for i in range(5)]}


def town(funds=0, reform=False):
    world = engine.create(5, 210801, dict(launch42.SETTINGS, event_rate=0))
    for p in world["people"]:
        p.update(saved_food=9, sleep_left=420, social_need=100)
    for p in world["people"]:
        transfer = min(p["cash"], funds)
        engine.transfer(world, p, None, transfer, "测试经费")
        funds -= transfer
    if reform:
        world["regimes"] = {
            "reform": {"start": 1, "end": 0, "name": "教育与再分配改革"}
        }
    return world


def simulation(world, *, work=False, food=False):
    seen = {}

    def send(key, route, messages):
        _, _, actor, slot, phase, *_ = key.split("/")
        if phase == "confirm":
            return policy.encode({"decision": "撤回"})
        if slot == "social":
            return policy.encode({"action": "本次不参与"})
        obs = json.loads(messages[1]["content"])
        seen[int(actor), slot] = obs
        options = obs["可选顶层字段及合法值"]
        title = "不补食材" if slot == "market" else "本次不参与"
        if food and slot == "market" and int(actor) == 0:
            title = "买1份"
        chosen = next(x for x in obs["选项"] if x["行动"].startswith(title))
        action = {"pick": chosen["编号"]}
        if work and slot == "work":
            job = next(x for x in obs["选项"] if "预计常规自营小时" in x)
            action["pick"] = job["编号"]
            if int(actor) < 2:
                action["hours"] = ("缩短2小时", "延长2小时")[int(actor)]
        if "leisure" in options:
            action["leisure"] = next(
                x["编号"] for x in options["leisure"] if x["活动"] == "阅读"
            )
        if slot == "market" and "技能课" in options.get("extra", []):
            action["extra"] = "技能课"
        return policy.encode(action)

    with menu41.menu_rules(), ThreadPoolExecutor(2) as pool:
        session = menu41.MenuSession(world, PLAN, pool, send)
        engine.advance(world, decisions=session)
        counts, errors = audit30.check_day(world, session.log)
        if errors:
            raise AssertionError(errors)
    return seen, session.log, counts


class Balance42Tests(unittest.TestCase):
    def test_child_support_cannot_use_up_the_last_food_credit(self):
        for apply, supply in ((True, 3), (False, 3), (True, 0)):
            with self.subTest(apply=apply, supply=supply):
                w = town()
                parent = w["people"][0]
                parent.update(cash=3, saved_food=0, kids=[5])
                w["fund"] = 18
                w["people"][4].update(cash=179, stock=supply)
                child = engine.resident(5, 0, [0])
                child.update(saved_food=0, sleep_left=420)
                w["people"].append(child)
                seen, log, _ = simulation(w, food=apply)
                self.assertIn([0, 5, 9, "抚养"], w["ledger"])
                menu = seen[0, "market"]["选项"]
                offer = next(x for x in menu if x["行动"].startswith("买1份"))
                self.assertEqual(offer["预览"]["应付"], 0)
                self.assertEqual(offer["预览"]["首份财政补差"], 9)
                receipt = log["210801/1/0/market"]["receipt"]
                filled = int(apply and supply > 0)
                self.assertEqual(receipt["食材财政补差"], 9 * filled)
                self.assertEqual(receipt["食材个人净支出"], 0)
                self.assertEqual(receipt["购入"], filled)
                self.assertEqual(
                    sum(n for _, _, n, label in w["ledger"] if label == "晚市首份补差"),
                    9 * filled,
                )

    def test_reform_free_course_is_actually_funded_taken_and_audited(self):
        w = town(150, True)
        w["serviceOrders"] = {"教育": [[4, 1]]}
        seen, log, counts = simulation(w)
        self.assertEqual(counts["免费技能课完成"], 1)
        self.assertEqual(engine.stats(w)["courses"], 1)
        self.assertEqual(w["industry"]["教育"]["public"], 1)
        self.assertEqual(w["industry"]["教育"]["requests42"], 4)
        self.assertIn([None, 4, 10, "免费技能课"], w["ledger"])
        self.assertNotIn("技能课", seen[4, "market"].get("服务价格", {}))
        student = next(p for p in w["people"] if p.get("freeCourse42"))
        for actor in range(4):
            market = seen[actor, "market"]
            self.assertEqual(market["服务价格"]["技能课"], 0)
            receipt = log[f"210801/1/{actor}/market"]["receipt"]
            self.assertEqual(receipt["服务支出"], 0)
            self.assertEqual(
                receipt.get("公共代付", 0), 10 if actor == student["id"] else 0
            )
        changed = deepcopy(w)
        for block in changed["people"][student["id"]]["plan"]:
            if block[2] == "技能课":
                block[1] -= 30
        self.assertIn(
            "技能课成交与实际时段或收费不符", audit30.check_day(changed, log)[1]
        )
        self.assertEqual(
            student["dailyRest"]["距每日两餐还差"], max(0, 2 - student["meals"])
        )
        second, _, _ = simulation(w)
        first = second[0, "work"]["昨日市场"]
        self.assertIn("招聘", first)
        self.assertNotIn("缺餐数", second[0, "work"]["上日生活记录"])

    def test_insufficient_budget_does_not_convert_to_paid_course(self):
        w = town(0, True)
        w["serviceOrders"] = {"教育": [[4, 5]]}
        _, log, counts = simulation(w)
        self.assertEqual(counts["免费技能课完成"], 0)
        self.assertEqual(engine.stats(w)["courses"], 0)
        self.assertEqual(
            log["210801/1/0/market"]["receipt"]["加购结果"], "公共预算不足"
        )
        self.assertFalse(any(why.endswith("技能课") for *_, why in w["ledger"]))
        w = town()
        w["serviceOrders"] = {"教育": [[4, 1]]}
        seen, _, _ = simulation(w)
        self.assertEqual(seen[0, "market"]["服务价格"]["技能课"], 10)
        self.assertEqual(sum(why == "技能课" for *_, why in w["ledger"]), 1)

    def test_cash_threshold_technology_and_quotation(self):
        w = town(reform=True)
        w.update(day=4, retired=[0, 2, 9])
        w["regimes"]["innovation"] = {"start": 2, "end": 0, "name": "技术扩散"}
        notices = crisis29.bulletin(w)
        self.assertIn("超过100", notices["教育与再分配改革"]["规则"])
        self.assertIn("最多16", notices["教育与再分配改革"]["规则"])
        self.assertIn("已经退出", notices["技术扩散"]["规则"])
        self.assertEqual(
            [policy42.levy(n, 8) for n in (100, 104, 105, 179, 180, 9999)],
            [0, 0, 1, 15, 16, 16],
        )
        for p in w["people"]:
            p.update(tool=1, care=0, worker=None, staff=[])
        for day in range(4, 24):
            w["day"] = day
            firm35.offer(w, w["people"], {})
            if w.get("firmOffers35"):
                break
        self.assertTrue(w["firmOffers35"])
        for offer in w["firmOffers35"].values():
            self.assertIn("已经退出", offer["条件"])

    def test_hours_are_authorized_and_visible_in_both_directions(self):
        w = town()
        p = w["people"][2]
        p["cash"] -= 60
        w["fund"] += 60
        seen, log, counts = simulation(w, work=True)
        self.assertEqual(counts["工时选择/常规"], 3)
        for i, adjustment in enumerate((-2, 2, 0, 0, 0)):
            obs = seen[i, "work"]
            row = log[f"210801/1/{i}/work"]
            job = next(
                item
                for item in obs["选项"]
                if row["mapping"][item["编号"]] == row["result"][0]
            )
            base = job["预计常规自营小时"]
            self.assertEqual(
                row["receipt"]["工作分钟"], 60 * min(10, base + adjustment)
            )
            self.assertTrue(
                all(x["效果"] for x in obs["可选顶层字段及合法值"]["leisure"])
            )
            if row["receipt"]["个人休闲"]["实际分钟"]:
                self.assertGreater(row["receipt"]["个人活动效果"]["通用技能增量"], 0)
        p.update(energy=99, debt=600, hours42="延长2小时")
        self.assertEqual(engine.self_employed_hours(w["cfg"], p, 7), 5)

    def test_same_draws_under_demand_events_and_first_order_safe(self):
        w = town()
        baskets = []
        for change in (-0.3, 0, 0.2):
            w["shock"] = {"effects": {"demand": change}}
            offered = []
            for day in range(1, 151):
                w["day"] = day
                for p in w["people"]:
                    self.assertEqual(policy42.food_limit(w, p, 1), 1)
                    offered.append(policy42.food_limit(w, p, 3))
            baskets.append(offered)
        self.assertTrue(
            all(
                1 <= low <= normal <= high <= 3
                for low, normal, high in zip(*baskets, strict=True)
            )
        )
        self.assertLess(sum(baskets[0]), sum(baskets[1]))
        self.assertLess(sum(baskets[1]), sum(baskets[2]))
        self.assertIn("88%", policy42.quantity_notice(w))

    def test_rationing_serves_empty_hungry_buyer_before_reserves(self):
        for packs in (1, 2):
            w = town()
            w.update(day=2, rationed=True)
            people = w["people"]
            for i, p in enumerate(people):
                p.update(
                    bench=False,
                    ordering=i < 3,
                    stock=packs if i == 4 else 0,
                    food=0,
                    pantry=(0, 1, 0, 0, 0)[i],
                    meals=(2, 0, 0, 0, 0)[i],
                    sales=0,
                    age=22,
                )
            orders = SimpleNamespace(orders=lambda *_: {0: 2, 1: 1, 2: 1})
            engine.market(w, people, people, random.Random(32), decisions=orders)
            self.assertEqual([p["food"] for p in people[:3]], [packs - 1, 0, 1])
            self.assertEqual(w["market"]["sold"], packs)

    def test_consuming_own_inventory_is_not_a_cash_sale(self):
        w = town()
        w.update(day=2)
        p = w["people"][0]
        p.update(
            age=22, ordering=True, food=0, pantry=0, meals=0, sales=0, cash=0, stock=1
        )
        engine.market(
            w,
            [p],
            [p],
            random.Random(3),
            decisions=SimpleNamespace(orders=lambda *_: {0: 1}),
        )
        self.assertEqual((w["market"]["ownUse"], p["sales"]), (1, 0))
        self.assertEqual((w["sell_rate"], p["sell_rate"]), (0.8, 0.8))
