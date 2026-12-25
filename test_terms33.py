"""Compare resident-facing quotes with offline settlements at their boundaries."""

import random
import unittest
from copy import deepcopy

from town import engine, institutions, relief29, terms33


class NonSocialTerms(unittest.TestCase):
    def setUp(self):
        self.obs = {
            "现金": 245,
            "住房价": 145,
            "设备价": 100,
            "设备剩余天数": 0,
            "合同天数": 4,
            "本人账本": {"设备欠款": 0},
            "当前事件": "平常",
            "食材单价": 8,
        }
        self.work = {"pick": "crew", "housing": "购房", "pool": "合作"}

    def test_only_confirmed_housing_reduces_investment_cash(self):
        obs = deepcopy(self.obs)
        proposal = terms33.terms("housing", self.work, obs, "招聘", False)
        self.assertEqual(proposal["购房后可用现金"], 100)
        self.assertIn("145币", proposal["实际后果"])
        self.assertIn("60币", proposal["实际后果"])
        self.assertIn("欠租", proposal["实际后果"])
        accepted = terms33.terms("crew", self.work, obs, "招聘", True)
        declined = terms33.terms("crew", self.work, obs, "招聘", False)
        self.assertEqual(accepted["此前已确认的购房支出"], 145)
        self.assertEqual(accepted["购房后可用现金"], 100)
        self.assertEqual(accepted["如购置设备首付"], 50)
        self.assertEqual(accepted["后续欠款"], 50)
        self.assertEqual(accepted["首付后未发工资余额"], 50)
        self.assertIn("4天", accepted["实际后果"])
        self.assertIn("先付工资", accepted["实际后果"])
        self.assertNotIn("购房后可用现金", declined)
        self.assertEqual(declined["后续欠款"], 0)
        self.assertEqual(declined["首付后未发工资余额"], 145)
        self.assertEqual(obs, self.obs)

    def test_equipment_quote_matches_actual_purchase_and_credit_limits(self):
        for price, cash, frozen in (
            (100, 84, False),
            (100, 85, False),
            (100, 134, False),
            (100, 135, False),
            (101, 86, False),
            (180, 155, False),
            (100, 134, True),
            (100, 135, True),
        ):
            with self.subTest(price=price, cash=cash, frozen=frozen):
                obs = {
                    **self.obs,
                    "现金": cash + self.obs["住房价"],
                    "设备价": price,
                    "当前事件": "信贷紧缩" if frozen else "平常",
                }
                proposal = terms33.terms("crew", self.work, obs, "招聘", True)
                world = {
                    "cfg": {"capital": price, "civic": True},
                    "day": 5,
                    "price": 8,
                    "fund": 0,
                    "ledger": [],
                    "regimes": {"credit": {}} if frozen else {},
                }
                p = {"id": 1, "tool": 0, "cash": cash, "balance": []}
                institutions.investment(
                    world, p, None, engine.transfer, lambda *_: None
                )
                if p["tool"]:
                    self.assertEqual(proposal["如购置设备首付"], cash - p["cash"])
                    self.assertEqual(proposal["后续欠款"], p["loan"])
                    self.assertEqual(proposal["首付后未发工资余额"], p["cash"])
                else:
                    self.assertIn("无法购置", proposal["实际后果"])
                    self.assertNotIn("如购置设备首付", proposal)

    def test_existing_equipment_and_unobserved_credit_state(self):
        obs = {**self.obs, "设备剩余天数": 9, "本人账本": {"设备欠款": 17}}
        proposal = terms33.terms("crew", {"pick": "crew"}, obs, "招聘", False)
        self.assertIn("已有设备", proposal["实际后果"])
        self.assertEqual(proposal["现有设备欠款"], 17)
        self.assertNotIn("如购置设备首付", proposal)
        # A credit regime can outlast the visible one-day announcement.
        ordinary = terms33.terms("crew", self.work, self.obs, "招聘", True)
        self.assertIn("分期开放时", ordinary["实际后果"])
        hidden = {
            **self.obs,
            "regimes": {"credit": {}},
            "来信": ["请立即确认"],
            "本人账本": {"设备欠款": 0, "已聘人数": 9},
            "昨日工资参考": 24,
        }
        self.assertEqual(
            terms33.terms("crew", self.work, hidden, "招聘", True), ordinary
        )

    def test_pool_describes_a_possible_payment_even_with_losses(self):
        proposal = terms33.terms("pool", self.work, self.obs, "招聘", True)
        self.assertEqual(proposal["行动"], "合作")
        self.assertEqual(proposal["原主选项"], "招聘")
        for fragment in ("无设备", "差额的一半", "向下取整", "全部现金", "亏损"):
            self.assertIn(fragment, proposal["实际后果"])

    def test_public_aid_payment_matches_the_supper_ledger(self):
        for price in (6, 7, 8):
            obs = {**self.obs, "食材单价": price}
            answer = {"pick": "1", "aid": "公共售餐"}
            proposal = terms33.terms("aid", answer, obs, "买1份食材", False)
            donor = {"id": 0, "aid": "公共售餐", "pantry": 7, "cash": 0, "balance": []}
            recipient = {"id": 1, "pantry": 0, "fastDays": 7, "links": {}}
            world = {
                "market": {"price": price},
                "day": 3,
                "fund": 100,
                "ledger": [],
                "evidence": [],
            }
            relief29.supper(world, [donor, recipient], random.Random(33))
            self.assertEqual(recipient["pantry"], 3)
            self.assertIn(f"每餐付{donor['cash'] // 3}币", proposal["实际后果"])
            self.assertIn(f"最多收入{donor['cash']}币", proposal["实际后果"])
            self.assertIn("可用公款", proposal["实际后果"])

    def test_private_aid_is_free_and_unrecognized_orders_fail(self):
        answer = {"pick": "0", "aid": "亲友赠餐"}
        proposal = terms33.terms("aid", answer, self.obs, "不补食材", False)
        for fragment in ("免费赠给", "自留至少3餐", "最多提供3餐", "到期承诺"):
            self.assertIn(fragment, proposal["实际后果"])
        self.assertNotIn("公共机构", proposal["实际后果"])
        for field in ("aid", "social", "unknown"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                terms33.terms(field, {"aid": "私下售餐"}, self.obs, "不补食材", False)
