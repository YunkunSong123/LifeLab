"""Regressions found while reviewing the two one-year offline worlds."""

import csv
import random
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from town import clockwork, engine, institutions
from town.experiment import trial


class StudyChecks(unittest.TestCase):
    def test_training_and_school_are_not_discretionary_time(self):
        p = engine.resident(0, 0)
        p.update(accounted=0, pending={}, free=0, extra_fatigue=0, bed=0)
        for i, title in enumerate(["转岗培训", "居家学习", "在校学习", "自学"]):
            p["plan"].append([15 * i, 15 * (i + 1), title, 3, "学习"])
            clockwork.physiology(p, 15 * (i + 1))
        self.assertEqual(p["minutes"]["学习"], 60)
        self.assertEqual(p["free"], 15)

    def test_empty_meal_cannot_restore_satiety(self):
        w = engine.create(8)
        p = w["people"][0]
        p.update(pantry=1, meals=0, missed_meals=0, satiety=15, queue=[])
        for t in (450, 780):
            p["plan"].append([t - 30, t, "用餐", 0, "用餐"])
            clockwork.finish(w, p, t, random.Random(2))
            self.assertEqual(p["satiety"], 60)
        self.assertEqual((p["pantry"], p["meals"], p["missed_meals"]), (0, 1, 1))

    def test_self_consumption_is_not_a_sale_or_an_unmet_order(self):
        w = engine.create(1)
        w.update(day=1, slots=0)
        rng = random.Random(1)
        p = w["people"][0]
        engine.money(w, [p], rng)
        p.update(cash=20, stock=1, ordering=True)
        engine.market(w, [p], [p], rng)
        self.assertEqual(w["market"]["ownUse"], 1)
        self.assertEqual(w["market"]["sold"], 0)
        self.assertEqual(w["market"]["waste"], 0)
        self.assertEqual(institutions.sector_slots(w), 0)

    def test_no_scripted_debate_in_default_world(self):
        w = engine.create(8)
        w["day"] = 28
        p = w["people"][0]
        p.update(
            role="受雇",
            identity=90,
            signals=[[2, i, "受雇", 1, False] for i in range(1, 5)],
        )
        engine.update_identity(w, p)
        self.assertGreater(p["identity"], 25)
        self.assertFalse(p["debate"])
        w["cfg"]["learning"] = True
        engine.update_identity(w, p)
        self.assertTrue(p["debate"])

    def test_raw_wealth_and_founder_denominator(self):
        w = engine.create(8)
        w["people"][0].update(cash=5, loan=20, staff=[1, 2])
        baby = engine.resident(8, 1, [0, 1])
        baby["welfare"] = 10
        w["people"].append(baby)
        s = engine.stats(w)
        self.assertEqual(s["negativeNet"], 1)
        self.assertEqual(s["founderHappy"], 80)
        self.assertNotEqual(s["happy"], s["founderHappy"])
        self.assertEqual((s["contracts"], s["activeBoss"], s["stableBoss"]), (2, 1, 0))

    def test_resident_export_matches_world(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "residents.csv"
            days = trial((42, 8, 3, "market"), path)
            with path.open(encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 32)
            self.assertEqual(rows[0]["welfare"], "")
            self.assertTrue(all(row["policy"] == "offline-rule" for row in rows))
            self.assertEqual(
                sum(int(r["staff"]) for r in rows[-8:]), days[-1]["contracts"]
            )
