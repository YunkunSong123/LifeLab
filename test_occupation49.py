"""Regressions for the isolated occupational mechanism and frozen-run boundaries."""

import unittest
from collections import Counter
from random import Random

from town import admit21, batch21, clockwork, economy, engine, industry, launch44
from town.v49 import jobs, protocol


class Occupations(unittest.TestCase):
    def setUp(self):
        self.world = engine.create(100, 490201, launch44.SETTINGS)
        self.person = self.world["people"][1]

    def test_profiles_and_balanced_interests(self):
        self.assertEqual(set(engine.JOBS), set(jobs.PROFILES))
        self.assertEqual(len(set(jobs.JOBS)), 39)
        routes = batch21.AgentSession(100, self.world["seed"], plan=admit21.plan21()).routes
        jobs.prepare(self.world)
        assignment = [p["interest49"] for p in self.world["people"]]
        self.assertEqual(assignment, jobs.interests(self.world["seed"], routes))
        for model in set(routes):
            counts = Counter(assignment[i] for i, r in enumerate(routes) if model == r)
            self.assertEqual(counts, {name: 4 for name in jobs.INTERESTS})
        self.world["people"].append(engine.resident(100, 1, [0, 1]))
        jobs.prepare(self.world)
        self.assertIn(self.world["people"][-1]["interest49"], jobs.INTERESTS)
        self.assertEqual(assignment, self.world["interests49"])

    def test_margin_quote_and_restore(self):
        p = self.person
        p.update(work=4, tool=30, upgraded=True)
        old = economy.expected_margin
        before = economy.revenue_margin(self.world, p)
        with protocol.careers():
            rows = []
            for job in (4, 5):
                p["work"] = job
                normal = engine.HOURS[job // 3]
                self.assertEqual(before, economy.revenue_margin(self.world, p))
                expected = before * (2 + economy.BASE_OUTPUT * jobs.JOBS[job].start / 100)
                self.assertAlmostEqual(
                    expected, economy.expected_margin(self.world, p, job // 3, normal, normal)
                )
                offer = economy.quote(self.world, p, normal)
                self.assertLessEqual(offer, int(expected))
                self.assertNotIn("newHire49", p)
                rows.append((expected, offer))
            self.assertGreater(rows[0][0], rows[1][0])
            self.assertGreater(rows[0][1], rows[1][1])
            self.world["fillRates"] = {"制造": 0}
            self.assertEqual(economy.quote(self.world, p, normal), 0)
        self.assertIs(economy.expected_margin, old)

    def test_worker_uses_owner_zero_and_respects_shortages(self):
        w, p = self.world, self.person
        jobs.prepare(w)
        industry.start(w)
        w.update(day=1, rationed=True, rawLost=0, rawUsed42=0, materials=0)
        boss = w["people"][0]
        boss.update(work=7, tool=30, raw=0)
        p.update(
            worker=0,
            work=1,
            job="搬运工",
            minutes={"工作": 360},
            compute=0,
            rawLost=0,
            impulse=0,
            interest49="动手",
        )
        with protocol.careers():
            clockwork.produce(w, p, Random(5))
        self.assertGreater(p["beforeInputs"], 0)
        self.assertEqual(p["units"], 0)
        self.assertEqual(w["rawLost"], p["beforeInputs"])
        self.assertEqual(boss["cash"], 100)
        self.assertEqual(p["shift49"]["职业"], "搬运工")
        self.assertEqual(p["shift49"]["基础耗能"], 6 * jobs.PROFILES["搬运工"].energy)
        self.assertLessEqual(p["impulse"], 0)

    def test_thin_quarter_and_night_do_not_charge_commuting(self):
        p = self.person
        p.update(job="夜间自营", work=7, accounted=0, extra_fatigue=0, pending={})
        p["plan"] = [[0, 5, "夜间自营", 4, "工作"]]
        with protocol.careers():
            clockwork.physiology(p, 5)
            p["plan"].append([5, 15, "通勤返程", 4, "通勤"])
            clockwork.physiology(p, 15)
            clockwork.physiology(p, 15)
        self.assertAlmostEqual(p["energy"], 100 - (5 * jobs.JOBS[7].energy + 10 * 5) / 60)
        self.assertEqual(p["minutes"], {"工作": 5, "通勤": 10})

    def test_repetition_overtime_skills_and_rest(self):
        p = self.person
        job = jobs.INDEX["研究助理"]
        p["week49"] = [[job, 8]] * 6
        repeat = jobs.conditions(p, job, 6)[1]
        p["week49"][-1] = [0, 8]
        after_change = jobs.conditions(p, job, 6)[1]
        for _ in range(6):
            jobs.settle(p)
        rested = jobs.conditions(p, job, 6)[1]
        self.assertGreater(repeat, after_change)
        self.assertGreater(after_change, rested)
        self.assertEqual(p["drive"], 0)
        start = jobs.productivity(p, job)
        p["specialty"][job // 3] = 12
        self.assertGreater(jobs.productivity(p, job), start)
        self.assertLess(jobs.conditions(p, job, 6)[1], rested)

    def test_interest_does_not_guarantee_output_or_change_welfare_directly(self):
        p = self.person
        p.update(work=26, impulse=0, units=1, interest49="分析")
        self.assertEqual(jobs.output(self.world, p, p, 0), 0)
        jobs.complete(p, 26, 6, *jobs.conditions(p, 26, 6), 0)
        self.assertGreater(p["impulse"], 0)
        self.assertEqual(p["welfare"], 80)
        p["impulse"] = 0
        p["interest49"] = "户外"
        jobs.complete(p, 26, 6, *jobs.conditions(p, 26, 6), 0)
        self.assertEqual(p["impulse"], 0)
        jobs.prepare(self.world)
        self.assertNotIn("shift49", p)

    def test_seeded_rounding_and_risk(self):
        p = self.person
        p["work"] = 32
        samples = []
        for day in range(1, 1001):
            self.world["day"] = day
            units = jobs.output(self.world, p, p, 10)
            self.assertEqual(units, jobs.output(self.world, p, p, 10))
            samples.append(units)
        self.assertAlmostEqual(sum(samples) / len(samples), 10.3, delta=0.2)
        self.assertLess(min(samples), 10)
        self.assertGreater(max(samples), 10)
