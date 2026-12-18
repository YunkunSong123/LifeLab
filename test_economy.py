import random
import unittest
from copy import deepcopy

from town import economy, engine


class EconomyTests(unittest.TestCase):
    def test_food_stock_is_not_discarded_or_bought_twice(self):
        self.assertEqual(economy.restock(0, 3), 3)
        self.assertEqual(economy.restock(3, 1), 0)
        self.assertEqual(economy.restock(5, 3), 1)
        self.assertEqual(economy.restock(9, 3), 0)
        w = engine.create(10)
        for _ in range(10):
            prior = [p["saved_food"] for p in w["people"]]
            engine.advance(w)
            for p, stock in zip(w["people"], prior):
                self.assertEqual(
                    p["saved_food"], stock + 3 * p["food"] - p["local_meals"]
                )
                self.assertLessEqual(p["saved_food"], 9)

    def test_dependent_budget_only_replenishes_missing_food_money(self):
        w = engine.create(2)
        w.update(ledger=[], price=9)
        guardian, child = w["people"]
        child.update(age=2, cash=2, saved_food=0)
        for _ in range(50):
            engine.fund_food(w, guardian, child)
        self.assertEqual((guardian["cash"], child["cash"]), (93, 9))
        child.update(cash=0, saved_food=3)
        engine.fund_food(w, guardian, child)
        self.assertEqual(guardian["cash"], 93)
        child.update(cash=0, saved_food=0)
        guardian["cash"] = 4
        engine.fund_food(w, guardian, child)
        self.assertEqual((guardian["cash"], child["cash"]), (0, 4))

    def test_specialization_and_diminishing_returns(self):
        p = engine.resident(0, 0)
        economy.learn(p, 1, 3)
        early = p["skill"]
        self.assertEqual(economy.proficiency(p, 2), 0)
        for _ in range(100):
            economy.learn(p, 0.2, 3)
        before = p["skill"]
        economy.learn(p, 1, 3)
        self.assertLess(p["skill"] - before, early)
        before = p["skill"]
        economy.retain_skills(p)
        self.assertLess(p["skill"], before)
        self.assertGreater(p["skill"], 0)

    def test_offer_reacts_to_vacancies_and_costs_without_role_labels(self):
        w = engine.create(8)
        p = w["people"][0]
        p.update(tool=50, sell_rate=1, last_quote=14)
        normal = economy.quote(w, p, 8)
        p.update(role="雇主", identity=100, group={"受雇": 100})
        self.assertEqual(economy.quote(w, p, 8), normal)
        p["unfilled"] = 1
        self.assertGreater(economy.quote(w, p, 8), normal)
        p.update(sell_rate=0.1)
        self.assertEqual(economy.quote(w, p, 8), 0)

    def test_costs_constrain_production_even_after_market(self):
        w = engine.create(1)
        w.update(day=1, slots=0)
        p = w["people"][0]
        rng = random.Random(8)
        engine.money(w, [p], rng)
        p.update(cash=2, missed_meals=0)
        engine.market(w, [p], [p], rng)
        self.assertEqual(economy.record_production(w, p, p, 5, engine.transfer), 2)
        engine.close_books(w, [p])
        self.assertEqual((p["profit"], p["stock"], p["cash"]), (-2, 2, 0))
        self.assertEqual(w["fund"], 2)
        self.assertEqual(w["market"]["supply"], 0)

    def test_rolling_dates_do_not_depend_on_an_old_anchor(self):
        p = engine.resident(0, 0)
        p["labor_days"] = ["雇主"] * 83
        self.assertEqual(economy.rolling_counts(p, "雇主"), (False, False, False))
        p["labor_days"] = (["雇主"] * 15 + ["自营"] * 13) * 3
        self.assertEqual(economy.rolling_counts(p, "雇主"), (True, True, False))
        p["labor_days"] = ["雇主"] * 60 + ["自营"] * 24
        self.assertEqual(economy.rolling_counts(p, "雇主"), (False, True, False))

    def test_settlement_and_policy_do_not_use_class_scores(self):
        w = engine.create(16)
        for _ in range(18):
            engine.advance(w)
        other = deepcopy(w)
        for p in other["people"]:
            p.update(role="受雇", identity=99, group={"受雇": -10})
        for town in [w, other]:
            engine.advance(town)
            s = town["history"][-1]
            self.assertEqual(
                s["postings"],
                s["vacancies"] + s["renewals"] + s["entrants"] - s["declines"],
            )
            # One coin per service, four per agricultural pack.
            self.assertEqual(
                s["output"] + 3 * town["foodAudit"]["made"], s["inputCosts"]
            )
            self.assertEqual(sum(p["co_net"] for p in town["people"]), 0)
        for a, b in zip(w["people"], other["people"]):
            for field in ["cash", "staff", "worker", "skill", "sales", "profit"]:
                self.assertEqual(a[field], b[field])
