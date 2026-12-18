import unittest
from copy import deepcopy

from town.engine import create, advance, stats
from town.shocks import REGIMES


class Institutions(unittest.TestCase):
    def test_eight_branches_have_equal_start_and_conserve_cash(self):
        parent = create(40, 42, {"event_rate": 0})
        for _ in range(15):
            advance(parent)
        for key in REGIMES:
            with self.subTest(key=key):
                w = deepcopy(parent)
                w["cfg"].update(shock_day=16, scenario=key)
                self.assertEqual(w["people"], parent["people"])
                advance(w)
                self.assertIn(key, w["regimes"])
                self.assertEqual(w["fund"] + sum(p["cash"] for p in w["people"]), 4000)
                self.assertTrue(all(p.get("loan", 0) >= 0 for p in w["people"]))

    def test_expiry_and_credit_default(self):
        w = create(8, 42, {"event_rate": 0, "scenario": "credit", "shock_day": 1})
        owner = w["people"][0]
        owner.update(loan=60, arrears=1, tool=80, work=1)
        advance(w, 5)
        self.assertEqual(owner["loan"], 42)
        w = create(8, 42, {"event_rate": 0, "scenario": "credit", "shock_day": 1})
        owner = w["people"][0]
        owner.update(loan=60, arrears=1, tool=80, work=1, cash=15)
        w["people"][1]["cash"] += 85
        advance(w)
        self.assertFalse(owner["tool"])
        self.assertEqual(stats(w)["badDebt"], 57)
        for _ in range(17):
            advance(w)
            self.assertEqual(stats(w)["financed"], 0)
        advance(w)
        self.assertNotIn("credit", w["regimes"])
        self.assertGreaterEqual(stats(w)["badDebt"], 57)

    def test_stacked_shocks(self):
        w = create(40, settings={"event_rate": 0})
        for day, key in enumerate(REGIMES, 1):
            w["cfg"].update(scenario=key, shock_day=day)
            advance(w)
        self.assertEqual(set(w["regimes"]), set(REGIMES))
        for _ in range(30):
            advance(w)
        self.assertEqual(set(w["regimes"]), {"reform", "innovation"})
        self.assertTrue(w["green_sector"])
        self.assertEqual(sum(p["cash"] for p in w["people"]) + w["fund"], 4000)

    def test_no_matches_when_orders_and_vacancies_are_zero(self):
        w = create(8, settings={"event_rate": 0})
        p = w["people"][0]
        p.update(displaced=1, training=3, returned=None, previous_job="店员")
        advance(w)
        self.assertIsNone(p["returned"])
        self.assertEqual(p["hours"], 0)

    def test_age_and_housing_constraints(self):
        w = create(
            12, settings={"scenario": "population", "shock_day": 1, "event_rate": 0}
        )
        p = w["people"][0]
        p["born"] = -62 * w["cfg"]["year"]
        advance(w)
        self.assertTrue(p["pensioner"])
        self.assertEqual(p["hours"], 0)
        w["cfg"].update(scenario="housing", shock_day=2)
        q = w["people"][1]
        p["cash"] += q["cash"]
        q["cash"] = 0
        advance(w)
        self.assertTrue(q["outer"])
        self.assertEqual(q["extraCommute"], 25)

    def test_merger_is_a_paid_asset_transfer(self):
        w = create(10, settings={"scenario": "merger", "shock_day": 1, "event_rate": 0})
        buyer, seller = w["people"][:2]
        buyer.update(cash=170, tool=80, basis=140, work=1)
        seller.update(cash=30, tool=70, basis=140, work=2)
        advance(w, 540)
        self.assertEqual(buyer["lines"], 1)
        self.assertEqual(seller["tool"], 0)
        self.assertTrue(
            any(
                row[3] == "作坊收购" and row[0] == 0 and row[1] == 1
                for row in w["ledger"]
            )
        )
        self.assertEqual(stats(w)["mergers"], 1)
