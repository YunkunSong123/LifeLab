"""Run the real daily decision, confirmation and settlement paths in memory."""

import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

from town import engine, firm35, launch30, policy, session33, social30

PLAN = {"models": [{"model": f"offline-{i}"} for i in range(5)]}
MERGER = {0: "确认", 1: "确认"}


def town(regime="merger"):
    # Seed 1 gives the one eligible firm an upgrade opportunity on day one.
    world = engine.create(5, 1, {**launch30.SETTINGS, "event_rate": 0})
    world["regimes"] = {
        regime: {
            "name": "并购放宽" if regime == "merger" else "技术扩散",
            "start": 1,
            "end": 1,
        }
    }
    buyer, seller = world["people"][:2]
    buyer.update(cash=220, tool=101, basis=140, stock=1)
    if regime == "merger":
        seller.update(cash=60, tool=101, basis=140, stock=3, loan=13)
    world["total"] = sum(p["cash"] for p in world["people"])
    return world


def advance(world, decisions, *, housing=False, recruit=False):
    """Only the transport is synthetic. Use the day's actual labels and aliases."""

    def send(key, route, messages):
        _, _, actor, slot, *phase = key.split("/")
        actor = int(actor)
        if phase[0] == "confirm":
            decision = decisions[actor] if phase[1] == "asset" else "确认"
            return policy.encode({"decision": decision})
        if slot == "social":
            return policy.encode({"action": "本次不参与"})
        obs = json.loads(messages[1]["content"])
        fields = obs["可选顶层字段及合法值"]
        hiring = slot == "work" and actor == 1 and recruit
        target = "用现有设备尝试招聘" if hiring else "本次不参与"
        answer = {
            "pick": next(x["编号"] for x in obs["选项"] if x["行动"].startswith(target))
        }
        if slot == "work" and actor in decisions and "asset" in fields:
            (action,) = fields["asset"]
            answer["asset"] = action
        if slot == "work" and actor == 0 and housing:
            answer["housing"] = "购房"
        return policy.encode(answer)

    with ThreadPoolExecutor(2) as pool:
        session = session33.Session(world, PLAN, pool, send)
        engine.advance(world, decisions=session)
    return session.log


def transactions(world):
    return [
        row
        for row in world["ledger"]
        if row[-1] in ("作坊收购", "清偿设备款", "自动化升级")
    ]


def work(log, actor, day=1):
    return log[f"1/{day}/{actor}/work"]


class FirmDecisions(unittest.TestCase):
    def test_both_parties_see_matching_terms_pay_once_and_transfer_inventory(self):
        world = town()
        log = advance(world, MERGER)
        for actor, side, result, net in (
            (0, "收购", "已收购", -58),
            (1, "出售", "已出售", 48),
        ):
            row = work(log, actor)
            obs = json.loads(row["messages"][1]["content"])
            self.assertEqual(obs["可选顶层字段及合法值"]["asset"], [side])
            quote = obs["作坊报价"]
            self.assertEqual(quote["行动"], side)
            self.assertEqual(quote["对方"], social30.label(world["people"][1 - actor]))
            self.assertEqual(quote["转移库存"], 3)
            self.assertEqual(quote["成交价"], 58)
            # The morning installment already reduced the outstanding loan.
            self.assertEqual(quote["卖方还贷"], 10)
            (check,) = row["confirmation33"]["checks"]
            self.assertEqual((check["field"], check["decision"]), ("asset", "确认"))
            self.assertEqual(check["terms"]["作坊报价"], quote)
            self.assertEqual(row["receipt"]["作坊交易"], result)
            self.assertEqual(row["receipt"]["作坊交易净收支"], net)
            final, _ = session33.replay_order(row, "work")
            self.assertEqual(final, {"pick": "pass", "asset": side})
        self.assertEqual(
            transactions(world), [[0, 1, 58, "作坊收购"], [1, None, 10, "清偿设备款"]]
        )
        buyer, seller = world["people"][:2]
        self.assertEqual((buyer["lines"], buyer["basis"]), (1, 198))
        self.assertEqual((seller["tool"], seller["loan"], seller["stock"]), (0, 0, 0))
        # The market discards half of the buyer's four unsold packs after acquisition.
        self.assertEqual((world["market"]["supply"], buyer["stock"]), (4, 2))
        self.assertEqual(world["takeovers"], 1)
        self.assertNotIn("firmOffers35", world)
        firm35.verify(world, log)

    def test_omission_or_withdrawal_on_either_side_prevents_merger(self):
        for decisions in (
            {},
            {0: "确认"},
            {1: "确认"},
            {0: "确认", 1: "撤回"},
            {0: "撤回", 1: "确认"},
        ):
            with self.subTest(decisions=decisions):
                world = town()
                log = advance(world, decisions)
                self.assertEqual(transactions(world), [])
                self.assertEqual(world["takeovers"], 0)
                self.assertEqual(world["people"][1]["loan"], 10)
                self.assertEqual(world["people"][1]["tool"], 100)
                for actor in (0, 1):
                    row = work(log, actor)
                    if actor not in decisions:
                        self.assertNotIn("confirmation33", row)
                    elif decisions[actor] == "撤回":
                        self.assertEqual(
                            row["confirmation33"]["checks"][0]["decision"], "撤回"
                        )
                        self.assertEqual(
                            session33.replay_order(row, "work")[0], {"pick": "pass"}
                        )
                    else:
                        self.assertIn("未成交", row["receipt"]["作坊交易"])
                        self.assertEqual(row["receipt"]["作坊交易净收支"], 0)

    def test_purchase_of_housing_and_seller_recruitment_block_incompatible_sales(self):
        for housing, recruit in ((True, False), (False, True)):
            with self.subTest(housing=housing, recruit=recruit):
                world = town()
                log = advance(world, MERGER, housing=housing, recruit=recruit)
                self.assertEqual(transactions(world), [])
                self.assertIn("未成交", work(log, 1)["receipt"]["作坊交易"])
                if housing:
                    checks = work(log, 0)["confirmation33"]["checks"]
                    self.assertEqual([c["field"] for c in checks], ["housing", "asset"])
                    self.assertEqual(checks[1]["terms"]["购房结算后可用现金"], 75)
                    self.assertTrue(world["people"][0]["home"])
                else:
                    self.assertEqual(work(log, 1)["result"][0], "crew")

    def test_approval_and_offer_expire_at_day_end(self):
        world = town()
        advance(world, {0: "确认"})
        log = advance(world, MERGER)
        for actor in (0, 1):
            row = work(log, actor, 2)
            obs = json.loads(row["messages"][1]["content"])
            self.assertNotIn("asset", obs["可选顶层字段及合法值"])
            self.assertNotIn("作坊报价", obs)
            self.assertNotIn("confirmation33", row)
        self.assertEqual(transactions(world), [])
        self.assertNotIn("firmOffers35", world)

    def test_upgrade_requires_explicit_authorization_and_available_cash(self):
        for decisions, housing in (
            ({}, False),
            ({0: "撤回"}, False),
            ({0: "确认"}, False),
            ({0: "确认"}, True),
        ):
            with self.subTest(decisions=decisions, housing=housing):
                world = town("innovation")
                if housing:
                    world["people"][0]["cash"] = 205
                    world["total"] -= 15
                log = advance(world, decisions, housing=housing)
                obs = json.loads(work(log, 0)["messages"][1]["content"])
                self.assertEqual(obs["可选顶层字段及合法值"]["asset"], ["升级"])
                upgraded = decisions.get(0) == "确认" and not housing
                self.assertEqual(bool(world["people"][0].get("upgraded")), upgraded)
                self.assertEqual(world["people"][0]["basis"], 164 if upgraded else 140)
                self.assertEqual(
                    transactions(world),
                    [[0, None, 24, "自动化升级"]] if upgraded else [],
                )
                if upgraded:
                    self.assertEqual(work(log, 0)["receipt"]["作坊交易净收支"], -24)
                firm35.verify(world, log)
                if upgraded:
                    altered = deepcopy(log)
                    check = work(altered, 0)["confirmation33"]["checks"][0]
                    check["terms"]["作坊报价"]["成交价"] = 99
                    with self.assertRaises(ValueError):
                        firm35.verify(world, altered)

    def test_ledger_rejects_duplicate_missing_or_changed_payments_and_mismatched_quotes(
        self,
    ):
        world = town()
        log = advance(world, MERGER)
        for change in (
            "duplicate",
            "missing",
            "amount",
            "terms",
            "approval",
            "sellerResult",
            "net",
        ):
            with self.subTest(change=change):
                altered, replies = deepcopy(world), deepcopy(log)
                payment, loan = transactions(altered)
                seller_check = work(replies, 1)["confirmation33"]["checks"][0]
                if change == "duplicate":
                    altered["ledger"].append(payment)
                elif change == "missing":
                    altered["ledger"].remove(loan)
                elif change == "amount":
                    payment[2] += 1
                elif change == "terms":
                    seller_check["terms"]["作坊报价"]["成交价"] += 1
                elif change == "sellerResult":
                    sale = next(
                        e
                        for e in altered["evidence"]
                        if e.get("assetResult") == "已出售"
                    )
                    sale["assetResult"] = "未成交"
                elif change == "net":
                    work(replies, 1)["receipt"]["作坊交易净收支"] += 1
                else:
                    seller_check["decision"] = "撤回"
                with self.assertRaises(ValueError):
                    firm35.verify(altered, replies)
