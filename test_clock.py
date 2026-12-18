import unittest
from copy import deepcopy

from town.engine import advance, create, resident
from town.server import Archive


class ClockTests(unittest.TestCase):
    def test_sleep_blocks_recruitment_and_queues_messages(self):
        w = create(8)
        for p in w["people"]:
            p.update(sleep_left=600)
        advance(w, 555)
        for p in w["people"]:
            self.assertIsNone(p["work"])
            self.assertEqual(p["plan"][-1][4], "睡眠")
            self.assertIn([540, "开工与招聘"], p["inbox"])
            self.assertTrue(all(item[-1] == "突发" for item in p["decisions"]))

    def test_no_early_output_or_overlaps(self):
        w = create(20, settings={"work_limit": 6})
        noon = advance(deepcopy(w), 720)
        for p in noon["people"]:
            self.assertEqual(p["units"], 0)
            self.assertEqual(sum(p["minutes"].values()), 720)
        advance(w)
        self.assertGreater(sum(p["units"] for p in w["people"]), 0)
        for p in w["people"]:
            self.assertLessEqual(p["minutes"].get("工作", 0), 360)
            self.assertEqual(sum(p["minutes"].values()), 1440)
            self.assertEqual(p["debt"], max(0, 480 - p["minutes"]["睡眠"]))
            self.assertEqual(
                [x for x in p["decisions"] if x[0] <= 720],
                noon["people"][p["id"]]["decisions"],
            )
            end = 0
            for a, b, title, site, cat in p["plan"]:
                self.assertEqual(a, end)
                self.assertLess(a, b)
                end = b
                if cat == "睡眠":
                    self.assertFalse(any(a < d[0] < b for d in p["decisions"]))
            self.assertEqual(end, 1440)

    def test_parent_awakes_at_recruitment(self):
        w = create(8, settings={"care": 0})
        w["people"].append(resident(8, 0, [0]))
        parent = w["people"][0]
        parent.update(sleep_left=540)
        parent["kids"].append(8)
        other = deepcopy(w)
        other["cfg"]["public_care"] = True
        advance(w)
        advance(other)
        self.assertEqual(parent["minutes"]["照护"], 240)
        self.assertEqual(parent["hours"], 0)
        self.assertEqual(other["people"][0]["care"], 0)
        self.assertGreater(other["people"][0]["hours"], 0)

    def test_preview_does_not_commit(self):
        db = Archive(":memory:")
        self.addCleanup(db.db.close)
        original = db.get(1, 0)
        v = db.view({"id": 1, "day": 1, "minute": 545})
        self.assertEqual(v["minute"], 545)
        self.assertEqual(db.last(1), 0)
        self.assertEqual(db.get(1, 0), original)
        db.step(1, 0, 1)
        self.assertEqual(
            db.view({"id": 1, "day": 1, "minute": 545})["person"], v["person"]
        )
        with self.assertRaises(ValueError):
            db.snapshot(1, 1, 547)


class TownEvents(unittest.TestCase):
    def test_paired_shocks(self):
        a = create(12, 42)
        b = create(12, 42, {"work_limit": 6})
        quiet = create(12, 42, {"event_rate": 0})
        seen = set()
        for _ in range(75):
            advance(a)
            advance(b)
            advance(quiet)
            self.assertIsNone(quiet["shock"])
            self.assertEqual(a["shock"], b["shock"])
            if a["shock"]:
                shock = a["shock"]
                seen.add(shock["kind"])
                self.assertLessEqual(shock["start"], a["day"])
                self.assertGreaterEqual(shock["end"], a["day"])
        self.assertEqual(seen, {"利好", "压力", "转型"})

    def test_effects_on_same_start(self):
        from town.shocks import EVENTS

        def run(index):
            w = create(40, 42, {"work_limit": 6})
            name, kind, description, effects = EVENTS[index]
            w["shock"] = dict(
                name=name,
                kind=kind,
                description=description,
                effects=effects,
                start=1,
                end=2,
            )
            advance(w)
            return w["history"][-1]

        self.assertGreater(run(0)["output"], run(4)["output"])
        self.assertLess(run(1)["transit"], run(5)["transit"])
        self.assertGreater(run(2)["salesUnits"], run(6)["salesUnits"])
