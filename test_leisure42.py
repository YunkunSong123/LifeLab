"""Regression tests for the chosen block, ordinary idle time and paired outings."""

import unittest
from math import exp
from types import SimpleNamespace

from town import clockwork, daily40, engine, launch40, leisure42, society


def resident(p, start, **values):
    p.update(
        plan=[],
        decisions=[],
        busy=start,
        bedtime=1380,
        queue=[],
        accounted=start,
        pending={},
        minutes={},
        free=0,
        impulse=0,
        extra_fatigue=0,
        capacity26=1,
        energy=50,
        strain=2,
        sick=False,
        hours=0,
        meet=None,
        offers=0,
    )
    p.update(values)
    return p


class LeisureTests(unittest.TestCase):
    def setUp(self):
        self.world = engine.create(2, 42, dict(launch40.SETTINGS, balance42=True))
        self.world.update(day=1, evidence=[])

    def complete(self, p):
        for t in range(p["accounted"] + 15, p["busy"] + 1, 15):
            clockwork.physiology(p, t, balance42=self.world["cfg"].get("balance42"))
        clockwork.finish(self.world, p, p["busy"], None)

    def select(self, title, minutes=60, **values):
        start = 1080 - minutes
        p = resident(engine.resident(0, -7920), start, **values)
        p["leisure40"] = {"choice": title, "minutes": 0, "start": None}
        self.assertTrue(daily40.schedule(p, start, clockwork.choose, clockwork.start))
        self.assertEqual(p["busy"], 1080)
        self.complete(p)
        self.assertFalse(daily40.schedule(p, 1080, clockwork.choose, clockwork.start))
        self.assertEqual(p["free"], minutes)
        self.assertNotIn("leisureEnergy42", p)
        return p

    def test_seven_effects_at_both_durations(self):
        # Energy, mood impulse, learning rate, health burden, immediate mental load.
        expected = {
            "散步": (-3, 2, 0, -0.5, 0),
            "阅读": (-3.5, 0, 0.015, 0, 1),
            "发呆": (-1, 1, 0, 0, -4),
            "听音乐": (-2, 3, 0, 0, 0),
            "自由休息": (5, 0, 0, 0, 0),
            "游戏": (-4, 5, 0, 0, 0),
            "自学": (-5, 0, 0.04, 0, 0),
        }
        self.assertEqual(set(daily40.ACTIVITIES), set(expected))
        for title, (energy, impulse, gain, strain, load) in expected.items():
            for minutes in (30, 60):
                with self.subTest(title=title, minutes=minutes):
                    scale = minutes / 60
                    p = self.select(title, minutes, debt=150)
                    self.assertEqual(p["energy"], 50 + energy * scale)
                    self.assertEqual(p["impulse"], impulse * scale)
                    self.assertAlmostEqual(
                        p["general"], 10 * (1 - exp(-gain * scale / 10))
                    )
                    self.assertEqual(p["skill"], p["general"])
                    self.assertEqual(p["strain"], 2 + strain * scale)
                    self.assertEqual(p["drive"], load * scale)
                    self.assertEqual(p["debt"], 150)
                    category = "学习" if title == "自学" else "休闲"
                    self.assertEqual(p["minutes"], {category: minutes})
                    detail = p["leisure40"]["effects"]
                    self.assertEqual(detail["精力变化"], energy * scale)
                    self.assertEqual(detail["通用技能增量"], round(p["general"], 6))
                    with self.assertRaises(ValueError):
                        clockwork.finish(self.world, p, 1080, None)

    def test_limits_capacity_and_existing_diminishing_returns(self):
        p = self.select("自由休息", energy=99)
        self.assertEqual(p["energy"], 100)
        self.assertEqual(p["leisure40"]["effects"]["精力变化"], 1)
        p = self.select("自由休息", capacity26=0.5, extra_fatigue=1)
        self.assertEqual(p["energy"], 51.5)
        self.assertEqual(self.select("散步", strain=0)["strain"], 0)
        self.assertEqual(self.select("发呆", drive=-99)["drive"], -100)
        p = self.select("阅读", capacity26=0.5, general=9.5)
        self.assertAlmostEqual(p["general"], 9.5 + 0.5 * (1 - exp(-0.0075 / 10)))

    def test_consecutive_days_and_day_off(self):
        for title, gains in (("听音乐", [3, 2, 1, 1, 3]), ("游戏", [5, 3, 1, 1, 5])):
            history = {}
            for day, expected in zip((1, 2, 3, 4, 6), gains):
                self.world["day"] = day
                p = self.select(title, **history)
                self.assertEqual(p["impulse"], expected)
                history["repeat42"] = p["repeat42"]
        self.world["day"] = 7
        self.assertEqual(self.select("听音乐", **history)["impulse"], 3)

    def test_rotation_preserves_first_day_rewards_but_does_not_treat_strain(self):
        game = self.select("游戏", strain=0)
        self.world["day"] += 1
        music = self.select("听音乐", strain=0, repeat42=game["repeat42"])
        walk = self.select("散步", strain=0)
        self.assertEqual(game["impulse"] + music["impulse"], 8)
        self.assertEqual(game["energy"] + music["energy"], 2 * walk["energy"])
        self.assertLess(self.select("散步")["strain"], self.select("游戏")["strain"])

    def test_no_bonus_before_completion_or_for_identically_named_fillers(self):
        p = resident(self.world["people"][0], 1020)
        p["leisure40"] = {"choice": "游戏", "minutes": 0, "start": None}
        self.assertTrue(daily40.schedule(p, 1020, clockwork.choose, clockwork.start))
        clockwork.physiology(p, 1050, balance42=True)
        self.assertEqual(p["energy"], 48)
        self.assertNotIn("effects", p["leisure40"])
        self.assertNotIn("repeat42", p)
        with self.assertRaises(ValueError):
            clockwork.finish(self.world, p, 1050, None)
        self.complete(p)
        clockwork.start(p, 1080, 60, "游戏", "休闲")
        self.complete(p)
        self.assertEqual(p["impulse"], 5)
        self.assertEqual(p["energy"], 43.5)
        self.assertEqual(p["repeat42"], [1, "游戏", 1])

    def test_filler_self_study_cap_is_separate_from_the_choice(self):
        p = self.select("自学", 30)
        for duration in (30, 30, 90):
            clockwork.start(p, p["busy"], duration, "自学", "学习")
            self.complete(p)
        self.assertEqual(p["autoStudy42"], 60)
        self.assertAlmostEqual(p["general"], 10 * (1 - exp(-0.025 / 10)))
        auto = resident(self.world["people"][0], 600)
        clockwork.start(auto, 600, 90, "自学", "学习")
        self.complete(auto)
        self.assertLess(auto["general"], self.select("阅读", 30)["general"])

    def test_load_has_a_capped_waking_cost_and_daze_changes_subsequent_cost(self):
        for load, cost in ((-1, 0), (8, 0), (12, 0.08), (18, 0.2), (100, 0.2)):
            p = self.select("自由休息", drive=load)
            self.assertAlmostEqual(p["energy"], 55 - cost)
            p["bed"] = 0
            clockwork.start(p, p["busy"], 60, "睡眠", "睡眠")
            self.complete(p)
            self.assertAlmostEqual(p["energy"], 64 - cost)
        for title, cost in (("发呆", 0), ("听音乐", 0.08), ("阅读", 0.1)):
            p = self.select(title, drive=12)
            before = p["energy"]
            clockwork.start(p, p["busy"], 60, "日常事务", "生活")
            self.complete(p)
            self.assertAlmostEqual(before - p["energy"], 2.5 + cost)

    def test_effects_can_be_printed_in_menu_order(self):
        for title in daily40.OPTIONS:
            self.assertTrue(leisure42.describe_item(title))
        self.assertIn("+5/+3/+1", leisure42.describe_item("游戏"))
        self.assertIn("不抵睡眠", leisure42.describe_item("自由休息"))
        self.assertNotIn("散步", leisure42.describe())
        self.assertNotIn("游戏", leisure42.describe())

    def test_legacy_and_children_do_not_acquire_new_effects(self):
        self.world["cfg"].pop("balance42")
        p = self.select("自由休息", drive=100)
        self.assertEqual(p["energy"], 47.5)
        self.assertNotIn("effects", p["leisure40"])
        self.assertEqual(
            self.select("自学", 30)["general"], self.select("自学")["general"]
        )
        self.world["cfg"]["balance42"] = True
        p = resident(self.world["people"][0], 600, age=9, drive=100)
        clockwork.start(p, 600, 60, "自学", "学习")
        self.complete(p)
        self.assertNotIn("autoStudy42", p)
        self.assertEqual(p["energy"], 47.5)
        self.assertGreater(p["general"], 0)

    def test_cultural_week_bonus_and_a_paid_show_are_separate(self):
        self.world["shock"] = {"effects": {"culture": True}}
        p, q = self.world["people"]
        for person in (p, q):
            resident(person, 1080, outing="电影")
        society.settle_pair(self.world, p, q, ("meet", ""), ("meet", ""))
        clockwork.start(p, 1080, 90, "电影", "社交")
        self.complete(p)
        self.assertEqual(p["impulse"], 4 + 2 + 2)
        self.assertEqual(p["outing42"]["额外效果"]["心情刺激"], 2)
        p.update(show40=True, pantry=1, local_meals=0, meals=0)
        clockwork.start(p, 1170, 30, "晚市与晚餐", "用餐")
        self.complete(p)
        clockwork.start(p, 1200, 60, "演出", "休闲")
        self.complete(p)
        self.assertEqual(p["impulse"], 16)
        self.assertEqual(p["outing42"]["活动"], "电影")
        self.assertNotIn("leisure40", p)

    def test_every_paired_choice_and_disagreement_award_both_residents_once(self):
        def meet(world, people, t):
            society.settle_pair(world, *people, ("meet", ""), ("meet", ""))

        outcomes = set()
        self.assertEqual(set(leisure42.PAIRS), {*engine.ACTS, "见面交谈"})
        for name in leisure42.PAIRS:
            with self.subTest(name=name):
                self.world["people"] = [engine.resident(i, -7920) for i in range(2)]
                p, q = self.world["people"]
                for person in (p, q):
                    resident(person, 1080, outing=name)
                if name == "见面交谈":
                    p["outing"], q["outing"] = "篮球", "联机游戏"
                controller = SimpleNamespace(social=meet)
                clockwork.gather(self.world, [p, q], 1080, None, controller)
                length = 90 if name in ("电影", "戏剧", "音乐节") else 60
                for person in (p, q):
                    self.assertEqual(person["impulse"], 4)
                    self.complete(person)
                    self.assertEqual(person["minutes"], {"社交": length})
                    self.assertEqual(person["outing42"]["活动"], name)
                    detail = person["outing42"]["额外效果"]
                    self.assertEqual(person["impulse"], 4 + detail["心情刺激"])
                    self.assertEqual(person["cash"], 100)
                    self.assertLessEqual(person["general"], 0.01)
                    with self.assertRaises(ValueError):
                        clockwork.finish(self.world, person, 1080 + length, None)
                self.assertEqual(p["outing42"], q["outing42"])
                outcomes.add((p["impulse"], p["strain"], p["drive"], p["general"] > 0))
        self.assertEqual(
            outcomes,
            {
                (5, 2, 0, False),
                (4, 1.5, 0, False),
                (4, 2, 0, True),
                (6, 2, 0, False),
                (4, 2, -2, False),
            },
        )
