import json
import random
import unittest
from copy import deepcopy

from town import engine, resilience
from town.development_demo import run
from town.server import development_summary, validate


class ReserveTests(unittest.TestCase):
    def setUp(self):
        self.world = engine.create(8, settings={"reserve_food": True})
        self.world.update(day=1, fund=20)
        self.world["people"][0]["cash"] -= 20
        self.world["people"][0].update(balance=[], sales=0)

    def market(self, packs, orders=0):
        w = self.world
        buyers = w["people"][1 : 1 + orders]
        for buyer in buyers:
            buyer.update(ordering=True, pantry=0, food=0, reasoning=[])
        return resilience.distribute(
            w, buyers, [w["people"][0]] * packs, random.Random(1), engine.transfer
        )

    def test_fifo_no_second_payment_and_expiry(self):
        self.market(2)
        self.world["day"] = 2
        self.market(3)
        self.assertEqual(self.world["fund"], 10)
        self.world = json.loads(json.dumps(self.world))
        self.world["day"] = 4
        self.assertEqual(self.market(0, 1)["reserveReleased"], 1)
        self.assertEqual(self.world["reserve_lots"], [[1, 1], [2, 3]])
        self.world["day"] = 5
        m = self.market(0, 4)
        self.assertEqual(
            (m["reserveExpired"], m["reserveReleased"], m["unserved"]), (1, 3, 1)
        )
        self.assertEqual(self.world["fund"], 10)
        self.assertEqual(self.world["people"][0]["sales"], 10)

    def test_recovery_fraction_and_budget(self):
        self.world["fund"] = 4
        self.world["cfg"]["recovery_percent"] = 50
        m = self.market(7, 1)
        self.assertEqual(
            (m["freshPacks"], m["reserveStored"], self.world["fund"]), (1, 1, 1)
        )
        self.world["day"] += 1
        m = self.market(1, 2)
        self.assertEqual((m["reserveReleased"], m["freshPacks"]), (1, 0))

    def test_limit_and_disabled_aging(self):
        self.world["cfg"]["reserve_capacity"] = 2
        self.assertEqual(self.market(8)["reserveStored"], 2)
        self.world["cfg"]["reserve_food"] = False
        self.world["day"] = 4
        engine.advance(self.world)
        self.assertEqual(self.world["market"]["reserveExpired"], 2)
        self.assertFalse(self.world["reserve_lots"])
        for invalid in (True, -1, 201):
            with self.assertRaises(ValueError):
                validate({"reserve_capacity": invalid})

    def test_default_off_and_replay(self):
        w = engine.create(8)
        engine.advance(w)
        self.assertNotIn("reserve_lots", w)
        self.assertFalse(development_summary(w))
        w["cfg"].update(reserve_food=True, nutrition_health=True, child_growth=True)
        for _ in range(10):
            engine.advance(w)
        clone = json.loads(json.dumps(w))
        engine.advance(clone)
        engine.advance(w)
        self.assertEqual(json.loads(json.dumps(w)), clone)


class DevelopmentTests(unittest.TestCase):
    def test_health_lag_bound_recovery(self):
        w = engine.create(8, settings={"nutrition_health": True})
        p = w["people"][0]
        p["meals"] = 0
        for _ in range(7):
            resilience.begin(w, p)
            self.assertEqual(p["health_load"], 0)
            resilience.settle_health(p)
        self.assertEqual(p["nutrition_health"], 96)
        resilience.begin(w, p)
        self.assertEqual(p["health_load"], 0.04)
        for _ in range(40):
            resilience.settle_health(p)
        self.assertEqual(p["nutrition_health"], 0)
        p["meals"] = 3
        for _ in range(60):
            resilience.settle_health(p)
        self.assertEqual(p["nutrition_health"], 100)

    def test_no_money_shortcut_or_unearned_support(self):
        w = engine.create(8)
        w["school_closed"] = False
        child = engine.resident(8, 0, [0, 1])
        child.update(age=4, care_minutes=0, school_minutes=0, meals=0)
        rich = deepcopy(child)
        rich["cash"] = 50000
        for p in (child, rich):
            resilience.settle_child(w, p)
            self.assertEqual((p["readiness"], p["growth_gain"]), (0, 0))
            p.update(meals=3, care_minutes=240)
            for _ in range(28):
                resilience.settle_child(w, p)
            self.assertEqual(p["readiness"], 100)
        self.assertEqual(child["general"], rich["general"])

    def test_school_illness_and_adulthood(self):
        rows = list(run(6))
        self.assertEqual([r["schoolMinutes"] for r in rows[:5]], [0, 360, 360, 0, 360])
        self.assertEqual([r["careMinutes"] for r in rows[:4]], [240, 60, 240, 240])
        self.assertEqual(rows[2]["job"], "居家学习")
        teen, adult = list(run(18))[:2]
        self.assertEqual(adult["educationTotal"], teen["educationTotal"])
        self.assertGreater(adult["general"], 0)
        self.assertEqual(adult["schoolMinutes"], "")

    def test_home_school_single_increment(self):
        p = dict(readiness=50, school_minutes=0)
        normal = resilience.learning_gain(p, "在校学习", 360, 0.005)
        home = resilience.learning_gain(p, "居家学习", 360, 0.02)
        self.assertAlmostEqual(normal, 0.00375)
        self.assertEqual(home, normal / 2)
        self.assertEqual(p["school_minutes"], 720)

    def test_attended_care_not_double_counted(self):
        for cfg, label in [
            ({"care": 1}, "付费托育"),
            ({"public_care": True}, "公共托育"),
        ]:
            day = next(run(6, **cfg))
            self.assertEqual((day["careKind"], day["careMinutes"]), (label, 360))
