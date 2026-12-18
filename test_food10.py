import random
import unittest

from town import engine, household
from town.server import meal_summary


class FoodTests(unittest.TestCase):
    def test_child_budget_cash_caps_and_transfer(self):
        w = engine.create(8)
        a, b = w["people"][:2]
        kid = engine.resident(8, 0, [0, 1])
        w.update(other_support=0, price=9)
        for p in (a, b, kid):
            p.update(balance=[], reasoning=[])
        a["cash"], b["cash"], kid["cash"] = 1, 12, 2
        household.contribute(w, a, [a, b], kid, engine.transfer)
        self.assertEqual((a["cash"], b["cash"], kid["cash"]), (1, 5, 9))
        self.assertEqual(w["other_support"], 7)
        kid["cash"] = 0
        b["away"] = True
        household.contribute(w, a, [a, b], kid, engine.transfer)
        self.assertEqual((a["cash"], b["cash"], kid["cash"]), (0, 5, 1))
        kid["saved_food"] = 3
        a["cash"] = 5
        household.contribute(w, a, [a, b], kid, engine.transfer)
        self.assertEqual(a["cash"], 5)

    def test_supper_never_takes_from_children_or_unrelated_adults(self):
        w = engine.create(8)
        a, b, outsider = w["people"][:3]
        kid = engine.resident(8, 0, [0, 1])
        for p in (a, b, kid, outsider):
            p.update(pantry=0, reasoning=[])
        a.update(partner=1, pantry=5)
        b.update(partner=0)
        outsider["pantry"] = 9
        count = household.supper([a, b, kid, outsider], random.Random(2))
        self.assertEqual(count, 3)
        self.assertEqual(outsider["pantry"], 9)
        self.assertEqual(a["pantry"], 2)
        self.assertGreaterEqual(min(b["pantry"], kid["pantry"]), 1)
        kid["pantry"] = 8
        b["pantry"] = 0
        self.assertEqual(household.supper([kid, b], random.Random(1)), 0)

    def test_public_cost_cannot_use_retained_stock_or_overdraw(self):
        for budget, percent, expected in [
            (0, 100, 0),
            (1, 100, 1),
            (5, 100, 2),
            (5, 50, 1),
            (5, 0, 0),
        ]:
            w = engine.create(
                8, settings={"recover_food": True, "recovery_percent": percent}
            )
            people = w["people"]
            w.update(day=1, slots=0, fund=budget)
            rng = random.Random(13)
            engine.money(w, people, rng)
            for p in people:
                p.update(
                    pantry=0, stock=0, ordering=True, cash=0, balance=[], reasoning=[]
                )
            seller = people[0]
            seller.update(stock=4, ordering=False)
            engine.market(w, people, people, rng)
            self.assertEqual(w["market"]["recovered"], expected)
            self.assertEqual(w["market"]["sold"], 0)
            self.assertEqual(w["market"]["waste"], 2 - expected)
            self.assertEqual(seller["stock"], 2)
            self.assertEqual((w["fund"], seller["cash"]), (budget - expected, expected))
            self.assertEqual(sum(p["food"] for p in people), expected)
            self.assertTrue(all(p["food"] <= 1 for p in people))

    def test_summary_excludes_birth_and_partial_days(self):
        w = engine.create(8)
        self.assertIsNone(meal_summary(w))
        w.update(day=1, minute=1200)
        self.assertIsNone(meal_summary(w))
        for p in w["people"]:
            p["meals"] = 4
        w["people"][0]["meals"] = 0
        w["people"].append(engine.resident(8, 1, [0, 1]))
        w["minute"] = 1440
        self.assertEqual(meal_summary(w)["child"]["n"], 0)
        self.assertEqual(meal_summary(w)["adult"], dict(n=8, zero=1, gap=3))

    def test_automatic_policy_not_mistaken_for_model_choice(self):
        for key in ("joint_food", "family_supper", "recover_food"):
            w = engine.create(10, settings={key: True})
            with self.assertRaises(ValueError):
                engine.advance(w, decisions=object())
            self.assertEqual(w["day"], 0)
