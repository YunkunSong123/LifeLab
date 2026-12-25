"""Outcome reporting must neither choose for residents nor change settlement."""

import json
import tempfile
import unittest
from pathlib import Path

from town import engine, feedback20, industry
from town.cognition17 import AgentSession
from town.demo17 import first_visible
from town.measure17 import Observer


class FeedbackTests(unittest.TestCase):
    def test_same_decisions_same_settlement_with_and_without_feedback(self):
        worlds = []
        for enabled in (True, False):
            world = engine.create(15, 1803)
            session = AgentSession(15, 1803, first_visible, feedback=enabled)
            for _ in range(4):
                engine.advance(world, decisions=session)
            for person in world["people"]:
                person.pop("dailyRest", None)
                person.pop("lastSettlement", None)
            worlds.append(world)
        self.assertEqual(*worlds)

    def test_previous_receipt_is_private_and_does_not_force_a_correction(self):
        def repeat_order(model, messages, budget):
            data = json.loads(messages[1]["content"])
            menu = data["选项"]
            target = "买1份食材" if "食材单价" in data else "本次不参与"
            code = next(m["编号"] for m in menu if m["行动"].startswith(target))
            return json.dumps({"pick": code})

        world = engine.create(10, 1804)
        session = AgentSession(10, 1804, repeat_order)
        for _ in range(2):
            engine.advance(world, decisions=session)
        found = 0
        for key, row in session.log.items():
            seed, day, actor, slot = key.split("/")
            seen = session.playback_context(key)["模型所见"]
            if day == "1":
                self.assertNotIn("上次同类选择与结算", seen)
                continue
            self.assertEqual(seen["上日生活记录"]["日"], 1)
            previous = session.log.get(f"{seed}/1/{actor}/{slot}")
            if not previous:
                continue
            self.assertEqual(seen["上次同类选择与结算"], previous["receipt"])
            if slot == "market":
                self.assertEqual(row["result"][0], "1")
                self.assertEqual(row["receipt"]["订单缺口"], 1)
                self.assertEqual(row["receipt"]["食材支出"], 0)
                found += 1
        self.assertGreater(found, 0)

    def test_failed_response_is_not_voluntary_inactivity(self):
        world = engine.create(5, 1805)
        session = AgentSession(5, 1805, lambda *_: "{}")
        engine.advance(world, decisions=session)
        observer = Observer()
        observer.collect(world, session)
        observer.collect(world, session)
        self.assertTrue(session.log)
        self.assertEqual(
            sum(row["系统回退"] for row in observer.outcomes.values()), len(session.log)
        )
        self.assertFalse(observer.behavior)
        self.assertTrue(all("lastSettlement" not in p for p in world["people"]))

    def test_market_relief_and_own_stock_cannot_be_mistaken_for_paid_goods(self):
        p = {
            "foodRequest": [3, 50, 10],
            "food": 2,
            "balance": [["商品交易", -10], ["商品交易", 10]],
        }
        order = {"pick": "3", "extras": {}}
        data = feedback20.market(p, order)
        self.assertEqual(
            [data[k] for k in ("购入", "自用库存", "订单缺口", "食材支出")],
            [1, 1, 1, 10],
        )
        p.update(food=1, recovered_pack=True, balance=[])
        data = feedback20.market(p, order)
        self.assertEqual([data[k] for k in ("购入", "救济", "订单缺口")], [0, 1, 3])

    def test_service_refusal_is_recorded_at_checkout(self):
        for item, cash, reason in [
            ("床垫", 5, "结账时余额不足"),
            ("床垫", 25, "无可用服务"),
            ("外卖", 25, "无食材可加工"),
        ]:
            world = engine.create(5, 1806)
            world.update(
                day=1,
                market={"sold": 0, "supply": 0, "ownUse": 0, "waste": 0},
            )
            person = world["people"][0]
            person.update(
                impulse=0,
                cash=cash,
                hours=0,
                pantry=0,
                food=0,
                shopping=item,
                pendingServiceReceipt=None,
                ordering=True,
                sick=False,
            )
            industry.supply(world)
            industry.shop(world, [person])
            self.assertEqual(person["pendingServiceReceipt"], reason)
            self.assertEqual(person["cash"], cash)

    def test_unmatched_request_discloses_no_peer_details(self):
        world = engine.create(5, 1807)
        person = world["people"][0]
        person["meet"] = None
        order = {"pick": "friend0", "peers": [[1, "隐私信息", 0, False, False]]}
        data = feedback20.social(world, person, order)
        self.assertEqual(
            data, {"意向": "交友", "对象": world["people"][1]["name"], "结果": "未见面"}
        )
        order["withdrawn"] = True
        self.assertEqual(feedback20.social(world, person, order)["结果"], "已撤回")

    def test_service_shortage_and_insufficient_cash_are_separate_from_payment(self):
        def shopper(model, messages, budget):
            obs = json.loads(messages[1]["content"])
            menu = obs["选项"]
            options = obs["附加选项"]
            answer = {"pick": menu[0]["编号"]}
            if "食材单价" in obs:
                orders = [m for m in menu if m["行动"].startswith("买")]
                choice = (
                    orders[0]
                    if orders
                    else next(m for m in menu if m["行动"].startswith("不补食材"))
                )
                answer["pick"] = choice["编号"]
                if "extra" in options:
                    answer["extra"] = options["extra"][0]
                if obs["日"] % 3 == 0:
                    answer["shift"] = "夜班"
            return json.dumps(answer, ensure_ascii=False)

        session = AgentSession(30, 13702, shopper)
        world = engine.create(30, 13702)
        for _ in range(15):
            engine.advance(world, decisions=session)
        seen = set()
        for record in session.log.values():
            receipt = record["receipt"]
            if "加购" not in receipt:
                continue
            outcome = receipt["加购结果"]
            seen.add(outcome)
            price = industry.PRICES[industry.GOODS[receipt["加购"]]]
            self.assertEqual(receipt["服务支出"], price if outcome == "成交" else 0)
        self.assertFalse(session.summary()["fallback"])
        self.assertTrue({"成交", "无可用服务", "结账时余额不足"} <= seen)

    def test_tampered_receipt_blocks_replay(self):
        world = engine.create(5, 1808)
        session = AgentSession(5, 1808, first_visible)
        engine.advance(world, decisions=session)
        next(iter(session.log.values()))["receipt"]["日"] = 999
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "replay.jsonl"
            session.write(path)
            replay = AgentSession(5, 1808, replay=path)
            with self.assertRaisesRegex(ValueError, "回放结算"):
                engine.advance(engine.create(5, 1808), decisions=replay)
