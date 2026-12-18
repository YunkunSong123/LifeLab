"""Check that today's financial choices apply only to the current parties."""

import random
import unittest
from copy import deepcopy
from unittest.mock import patch

from town import crisis29, engine, institutions, society, terms33


def town():
    world = engine.create(4, 4, {"social30": True, "crisis29": True})
    world.update(day=20, house_price=145, slots=0, evidence=[], regimes={})
    for p in world["people"]:
        p.update(
            care=0,
            cash=200,
            sick=False,
            hours=0,
            worker=None,
            staff=[],
            impulse=0,
            site=0,
        )
    return world


class FinanceChecks(unittest.TestCase):
    def test_only_reciprocal_cohabiting_guardians_can_share_food_costs(self):
        for partners, live_together, budget, payers in (
            ((1, 0), True, "共同", 2),
            ((1, 0), True, "独立", 1),
            ((1, 0), False, "共同", 1),
            ((1, 3), True, "共同", 1),
            ((2, 3), True, "共同", 1),
        ):
            with self.subTest(
                partners=partners, live_together=live_together, budget=budget
            ):
                world = town()
                a, b, c, d = world["people"]
                a.update(partner=partners[0], together=True, budgetChoice="共同")
                b.update(
                    partner=partners[1], together=live_together, budgetChoice=budget
                )
                c.update(partner=0, together=True, budgetChoice="共同")
                d.update(partner=1, together=True, budgetChoice="共同")
                child = engine.resident(4, 2, [0, 1])
                child.update(age=8, sick=False)
                world["people"].append(child)
                engine.money(world, world["people"], random.Random(1))
                payments = [row for row in world["ledger"] if row[3] == "抚养"]
                self.assertEqual(len(payments), payers)
                self.assertEqual(sum(row[2] for row in payments), world["price"])
                self.assertEqual(child["cash"], world["price"])

    def test_separation_and_new_relationship_clear_shared_budget(self):
        world = town()
        a, b, c, _ = world["people"]
        a.update(partner=1, together=True, since=2, budgetChoice="共同")
        b.update(partner=0, together=True, since=2, budgetChoice="共同")

        def split(w, p, t, slot, menu, rule, **kwargs):
            pick = "split0" if p is a else "pass"
            if p is a:
                self.assertIn(pick, menu)
            w["evidence"].append({"pick": pick})
            return pick, ""

        controller = society.Controller(None)
        with patch.object(controller, "decide", side_effect=split):
            controller.social(world, [a, b], 1080)
        for p in (a, b):
            self.assertIsNone(p["partner"])
            self.assertFalse(p["together"])
            self.assertNotIn("budgetChoice", p)
        # An older snapshot can still carry a deceased partner's agreement.
        c.update(together=True, budgetChoice="共同")
        for _ in range(2):
            society.settle_pair(world, a, c, ("date", ""), ("date", ""))
        self.assertEqual((a["partner"], c["partner"]), (2, 0))
        self.assertFalse(c["together"])
        self.assertNotIn("budgetChoice", c)

    def test_work_menu_tracks_real_investment_gate(self):
        for cash, frozen, changes in (
            (114, False, {}),
            (115, False, {}),
            (174, True, {}),
            (175, True, {}),
            (200, False, {"credit_hold": 20}),
            (200, False, {"credit_hold": 19}),
            (200, False, {"sold_day": 20}),
            (200, False, {"sell_rate": 0}),
        ):
            with self.subTest(cash=cash, frozen=frozen, changes=changes):
                world = town()
                if frozen:
                    world["regimes"]["credit"] = {}
                p = world["people"][0]
                p.update(cash=cash, **changes)
                controller = society.Controller(None)
                with patch.object(
                    controller, "decide", return_value=("pass", "")
                ) as decide:
                    controller.work(world, [p], {})
                menu = decide.call_args.args[4]
                institutions.investment(world, p, None, engine.transfer, engine.note)
                self.assertEqual("crew" in menu, bool(p["tool"]))
                if frozen and p["tool"]:
                    self.assertIn("仅可全款", menu["crew"])
                    self.assertEqual(p["loan"], 0)

    def test_active_credit_freeze_survives_other_concurrent_announcements(self):
        world = town()
        world["regimes"] = {
            "innovation": {"name": "技术扩散", "start": 1, "end": 0},
            "credit": {"name": "信贷紧缩", "start": 12, "end": 29},
        }
        events = crisis29.bulletin(world)
        obs = {
            "现金": 275,
            "住房价": 145,
            "设备价": 140,
            "设备剩余天数": 0,
            "当前事件": "、".join(events),
            "生效中规则": events,
        }
        original = deepcopy(obs)
        for exclude in ("当前事件", "生效中规则", None):
            partial = {k: v for k, v in obs.items() if k != exclude}
            offer = terms33.terms("crew", {"pick": "crew"}, partial, "招聘", True)
            self.assertEqual(offer["购房后可用现金"], 130)
            self.assertIn("暂停分期", offer["实际后果"])
            self.assertIn("不能招聘", offer["实际后果"])
            self.assertNotIn("如购置设备首付", offer)
            self.assertNotIn("后续欠款", offer)
        self.assertEqual(obs, original)

    def test_existing_equipment_and_historical_menu(self):
        world = town()
        world["regimes"]["credit"] = {}
        p = world["people"][0]
        p.update(cash=130, tool=9)
        self.assertIn("现有设备", society.crew_offer(world, p))
        p["stock"] = 4
        self.assertIsNone(society.crew_offer(world, p))
        p["tool"] = 0
        world["cfg"]["social30"] = False
        self.assertEqual(
            society.crew_offer(world, p), "尝试购设备并招聘，允许分期，先付工资"
        )
