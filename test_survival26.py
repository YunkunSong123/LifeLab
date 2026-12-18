import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from town import engine, launch21, launch26, meter21, survival26


def day(person, meals, minutes):
    person.update(
        meals=meals,
        minutes={"睡眠": minutes},
        debt=max(0, person.get("debt", 0) + 480 - minutes),
    )
    survival26.settle(person)


class SurvivalTests(unittest.TestCase):
    def test_fasting_death_and_settlement(self):
        world = engine.create(30, 210801, {"survival26": True})
        engine.advance(world)
        p = world["people"][0]
        p.update(mealDeficit=0, fastDays=0)
        for _ in range(13):
            day(p, 0, 480)
        self.assertNotIn("fatal26", p)
        day(p, 0, 480)
        engine.advance(world)
        self.assertFalse(p["alive"])
        self.assertEqual(p["deathCause"], "饥饿")
        self.assertEqual(p["cash"], 0)
        engine.advance(world)
        self.assertEqual(world["deaths"], 1)

    def test_recovery_and_sleep(self):
        p = {}
        day(p, 0, 360)
        self.assertLess(p["capacity26"], 0.8)
        day(p, 3, 540)
        day(p, 3, 540)
        self.assertEqual(p["capacity26"], 1)
        for _ in range(2):
            day(p, 3, 0)
        self.assertNotIn("fatal26", p)
        day(p, 3, 0)
        self.assertEqual(p["fatal26"], "睡眠不足")

    def test_chronic(self):
        for meals, minutes, days in [(1, 480, 30), (3, 240, 12)]:
            p = {}
            for _ in range(days - 1):
                day(p, meals, minutes)
            self.assertNotIn("fatal26", p)
            day(p, meals, minutes)
            self.assertIn("fatal26", p)

    def test_offline_resume(self):
        plan = launch21.admit21.plan21()
        with (
            TemporaryDirectory() as folder,
            patch.dict(launch21.STAGES, formal=([210801, 210802], 2)),
        ):
            journal = meter21.Journal(
                Path(folder) / "study.sqlite", launch26.specification(plan)
            )
            self.addCleanup(journal.db.close)
            meter = meter21.Meter(journal, plan, 5, launch21.simulated, True)
            launch21.simulate(
                "formal", plan, journal, meter, work_info=True, survival=True
            )
            fee = meter.spent
            launch21.simulate(
                "formal", plan, journal, meter, work_info=True, survival=True
            )
            self.assertEqual(meter.spent, fee)
            for i in (1, 2):
                self.assertIn("capacity26", journal.latest(i)["people"][0])
            journal.db.close()
