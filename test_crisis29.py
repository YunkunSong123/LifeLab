import random
import unittest

from town import crisis29, engine, institutions, relief29, shocks, society


class CrisisTests(unittest.TestCase):
    def test_sixty_clear_days(self):
        w = engine.create(settings=crisis29.SETTINGS)
        w["cfg"].update(scenario="resources", event_rate=0)
        for day in (53, 67, 126, 127):
            w["day"] = w["cfg"]["shock_day"] = day
            shocks.dawn(w)
            self.assertEqual("resources" in w["regimes"], day in (53, 127))
            self.assertEqual(bool(w["shock"]), day in (53, 127))
        self.assertEqual(w["majorEnds"]["原料断供"], 140)

    def test_shared_disaster_window(self):
        w = engine.create(settings=crisis29.SETTINGS)
        for day, code in [
            (1, "housing"),
            (2, "wave"),
            (28, "credit"),
            (88, "population"),
            (89, "resources"),
        ]:
            w["day"] = day
            w["cfg"].update(shock_day=day, scenario=code)
            shocks.dawn(w)
            self.assertEqual(bool(w["shock"]), day in (1, 89))
            self.assertLessEqual(
                len(shocks.MAJOR.intersection(crisis29.active_events(w))), 1
            )

    def test_forced_crisis_cannot_cancel_outage(self):
        w = engine.create(settings=crisis29.SETTINGS)
        w.update(day=3, shock={"name": "限电检修", "start": 1, "end": 5})
        w["cfg"].update(shock_day=3, scenario="credit", event_rate=0)
        shocks.dawn(w)
        self.assertEqual(w["shock"]["name"], "限电检修")
        self.assertNotIn("credit", w["regimes"])

    def test_outbreak_extends_window(self):
        w = engine.create(settings=crisis29.SETTINGS)
        w["people"][0]["sick_until"] = 8
        for day in (8, 68, 69):
            w["day"] = day
            w["cfg"].update(shock_day=day, scenario="housing")
            shocks.dawn(w)
            self.assertEqual("housing" in w["regimes"], day == 69)

    def test_high_frequency(self):
        for seed in (210801, 210802):
            w = engine.create(seed=seed, settings=crisis29.SETTINGS)
            w["cfg"]["event_rate"] = 100
            last_end = -100
            for day in range(1, 1081):
                w["day"] = day
                shocks.dawn(w)
                self.assertLessEqual(
                    len(shocks.MAJOR.intersection(crisis29.active_events(w))), 1
                )
                event = w.get("shock")
                if event and event["start"] == day and event["name"] in shocks.MAJOR:
                    self.assertGreater(day - last_end, 60)
                    last_end = w["majorEnds"][event["name"]]

    def test_emergency_repayment(self):
        w = engine.create(1, settings=crisis29.SETTINGS)
        w.update(day=1, regimes={"credit": {}}, price=15)
        p = w["people"][0]
        p.update(loan=40, tool=100, arrears=1, cash=24, balance=[])
        for day in range(1, 4):
            w["day"] = day
            institutions.prepare(w, w["people"], engine.transfer, engine.note)
        self.assertEqual(
            (p["cash"], p["loan"], w["fund"], w["failures"]), (20, 36, 4, 0)
        )

    def test_emergency_rent(self):
        w = engine.create(1, settings=crisis29.SETTINGS)
        w.update(day=1, regimes={"housing": {}}, price=15)
        p = w["people"][0]
        p.update(cash=22, rentDebt=4, balance=[], minutes={})
        institutions.settle(w, p, engine.transfer)
        self.assertEqual((p["cash"], p["rentDebt"], w["fund"]), (17, 4, 5))

    def test_epidemic_payment(self):
        w = engine.create(2, settings=crisis29.SETTINGS)
        w.update(day=2, regimes={}, fund=12, subsidy=8)
        for p in w["people"]:
            p.update(sick=True, sick_until=4, balance=[], saved_food=1)
        engine.money(w, w["people"], random.Random(1))
        self.assertEqual([p["support"] for p in w["people"]], [2, 2])
        self.assertEqual(w["fund"], 8)

    def test_departure_cap(self):
        w = engine.create(100, settings=crisis29.SETTINGS)
        w.update(day=1, regimes={"population": {"start": 1}})
        for p in w["people"]:
            p.update(cash=50, care=int(p["id"] < 10))
        institutions.prepare(w, w["people"], engine.transfer, engine.note)
        self.assertFalse(any(p["away"] for p in w["people"][:10]))
        self.assertLessEqual(sum(p["away"] for p in w["people"]), 20)

    def critical(self):
        p = {"meals": 1, "minutes": {"睡眠": 480}, "mealDeficit": 29, "debt": 0}
        relief29.settle_care({"day": 1}, p)
        self.assertNotIn("fatal26", p)
        return p

    def test_care_deadline(self):
        p = self.critical()
        for day in range(2, 7):
            relief29.settle_care({"day": day}, p)
            self.assertEqual(p["careDeadline"], 6)
            self.assertEqual("fatal26" in p, day == 6)

    def test_recovery(self):
        p = self.critical()
        p.update(meals=2, treated=2)
        relief29.settle_care({"day": 2}, p)
        self.assertEqual(p["mealDeficit"], 28)
        self.assertEqual(p["careStreak"], 1)
        relief29.settle_care({"day": 3}, p)
        self.assertNotIn("careDeadline", p)
        self.assertEqual(p["recoveredDay"], 3)

    def test_hard_limits(self):
        for key, value in (("fastDays", 13), ("awakeDays", 2), ("severeDebt", 1080)):
            p = self.critical()
            p[key] = value
            p.update(meals=0, minutes={} if key != "fastDays" else {"睡眠": 480})
            relief29.settle_care({"day": 2}, p)
            self.assertIn("fatal26", p)

    def test_consent_and_conservation(self):
        w = engine.create(3, settings=crisis29.SETTINGS)
        w.update(day=1, market={"price": 9}, fund=4, subsidy=1, evidence=[])
        a, b, c = w["people"]
        a.update(pantry=4, partner=2)
        b.update(pantry=8)
        c.update(pantry=0, mealDeficit=30, partner=0)
        relief29.supper(w, w["people"], random.Random(1))
        self.assertEqual(c["pantry"], 0)
        a.update(aid="亲友赠餐")
        b.update(aid="公共售餐", balance=[])
        relief29.supper(w, w["people"], random.Random(1))
        self.assertEqual([p["pantry"] for p in w["people"]], [3, 7, 2])
        self.assertEqual(w["fund"], 1)
        self.assertEqual(c["meal_received"], 2)
        with self.assertRaises(ValueError):
            society.validate_fields(
                {"pick": "pass", "aid": "公共售餐"}, {"aid": ["公共售餐"]}
            )
