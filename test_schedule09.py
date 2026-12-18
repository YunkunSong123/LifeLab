import json
import unittest

from town import community, engine, schedule


class ScheduleTests(unittest.TestCase):
    def test_shift_after_care_requires_full_day_capacity(self):
        for flex, job, expected in [(False, 6, 0), (True, 6, 6), (True, 0, 0)]:
            with self.subTest(flex=flex, job=job):
                w = engine.create(
                    8, 42, settings={"care": 0, "event_rate": 0, "flex_start": flex}
                )
                w["people"].append(engine.resident(8, 0, [1]))
                boss, worker = w["people"][:2]
                boss.update(tool=100, basis=140, work=job)
                worker["contract"] = [0, 14, 9]
                engine.advance(w)
                self.assertEqual(worker["care"], 4)
                self.assertEqual(worker["late_shift"], expected)
                self.assertEqual(worker["paid"], 9 if expected else 0)
                if expected:
                    self.assertEqual(worker["minutes"]["工作"], 360)
                    self.assertEqual(sum(worker["minutes"].values()), 1440)

    def test_rotation_accounts_for_recent_burden_without_changing_payments(self):
        w = engine.create(5, 17)
        boss, a, b = w["people"][:3]
        boss.update(tool=100, work=6)
        a.update(contract=[0, 12, 9], care=4, care_week=[0], reasoning=[])
        b.update(care=0, care_week=[4] * 7, reasoning=[])
        cash = [a["cash"], b["cash"]]
        self.assertEqual(schedule.coordinate(w, [(a, [a, b], 4)]), 4)
        self.assertEqual([a["care"], b["care"]], [0, 4])
        w["cfg"]["rotate_care"] = True
        self.assertEqual(schedule.coordinate(w, [(b, [a, b], 4)]), 4)
        self.assertEqual([a["care"], b["care"]], [4, 0])
        self.assertEqual(cash, [a["cash"], b["cash"]])

    def test_social_consent_and_end(self):
        w = engine.create(5, 17)
        a, b = w["people"][:2]
        picks = iter(
            [
                "meet0",
                "pass",
                "meet0",
                "meet0",
                "friend0",
                "meet0",
                "friend0",
                "friend0",
                "end0",
                "meet0",
            ]
        )
        session = community.CommunitySession(
            5, 17, lambda route, messages: json.dumps({"pick": next(picks)})
        )
        for day, met, friends in [
            (1, False, False),
            (2, True, False),
            (3, True, False),
            (4, True, True),
            (5, False, False),
        ]:
            w["day"] = day
            for p in (a, b):
                p.update(
                    pantry=2,
                    busy=1080,
                    stock=0,
                    paid=0,
                    care=0,
                    sick=False,
                    site=4,
                    meet=None,
                    activity="休息",
                    offers=0,
                    decisions=[],
                    reasoning=[],
                    queue=[],
                )
            session.social(w, [a, b], 1080)
            for p, q in ((a, b), (b, a)):
                self.assertEqual(p["meet"] is not None, met)
                self.assertEqual(
                    bool(p["links"].get(str(q["id"]), {}).get("friend")), friends
                )
        self.assertEqual(session.metrics["newFriends"], 1)

    def test_memory_complete_blocks_only(self):
        p = dict(
            paid=1, sales=2, minutes={"工作": 60, "照护": 30}, meals=2, role="hidden"
        )
        for day in range(1, 28 * 41 + 1):
            community.record_day({"day": day}, p)
            if day == 27:
                self.assertFalse(community.recall(p, "work"))
            if day == 56:
                self.assertEqual(len(community.recall(p, "social")), 2)
        self.assertEqual(len(p["periods"]), 40)
        memory = community.recall(p, "market")
        self.assertEqual(list(memory), ["第29-56日", "第1121-1148日"])
        self.assertEqual(memory["第29-56日"], {"工资": 28, "销售": 56, "餐数": 56})
