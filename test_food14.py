import random
import unittest

from town import engine, resilience
from town.food14 import POLICIES
from town.local14 import conditional_schema
from town.policy import validate
from town.server import Archive


class FoodPilot(unittest.TestCase):
    def test_uses_previous_deficit_and_does_not_discard_on_target_drop(self):
        self.assertEqual(resilience.target_stock([100] + [0] * 14), 0)
        self.assertEqual(resilience.target_stock([1] + [0] * 13), 1)
        w = engine.create(10, 42, POLICIES["按需仓"])
        w.update(fund=50, day=1)
        supplier = w["people"][0]
        supplier.update(balance=[], sales=0)
        people = w["people"][1:3]
        for p in people:
            p.update(ordering=True, pantry=0, food=0, reasoning=[])

        def market(clients, count):
            return resilience.distribute(
                w, clients, [supplier] * count, random.Random(4), engine.transfer
            )

        self.assertEqual(market(people, 0)["reserveTarget"], 0)
        w["day"] = 2
        self.assertEqual(market([], 20)["reserveStored"], 6)
        self.assertEqual(w["fund"], 38)
        w["day"] = 3
        third = market([], 20)
        self.assertEqual((third["reserveTarget"], third["reserveClose"]), (3, 6))
        w["day"] = 4
        self.assertEqual(market(people, 0)["reserveReleased"], 2)
        w["day"] = 6
        self.assertEqual(market([], 0)["reserveExpired"], 4)
        self.assertEqual(w["fund"], 38)

    def test_requires_reserve(self):
        archive = Archive(":memory:")
        self.addCleanup(archive.db.close)
        with self.assertRaisesRegex(ValueError, "按需补库"):
            archive.view(
                {"action": "new", "n": 10, "seed": 1, "cfg": {"adaptive_reserve": True}}
            )
        with self.assertRaisesRegex(ValueError, "按需补库"):
            archive.view(
                {"action": "fork", "id": 1, "day": 0, "cfg": {"adaptive_reserve": True}}
            )

    def test_conditional_menu_preserves_validation(self):
        allowed = {"pool": ["合作", "独立"]}
        data = {
            "选项": {"job1": "工作", "meet2": "会面", "pass": "跳过"},
            "附加选项": allowed,
        }
        variants = conditional_schema(data)["oneOf"]
        choices = {
            pick: v["properties"]
            for v in variants
            for pick in v["properties"]["pick"]["enum"]
        }
        self.assertEqual(set(choices), set(data["选项"]))
        self.assertIn("message", choices["meet2"])
        self.assertNotIn("message", choices["job1"])
        self.assertNotIn("pool", choices["pass"])
        with self.assertRaises(ValueError):
            validate('{"pick":"job1","message":"hi"}', data["选项"], allowed)
