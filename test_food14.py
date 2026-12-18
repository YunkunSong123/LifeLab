import json
import random
import unittest
from pathlib import Path

from town import engine, resilience
from town.food14 import POLICIES
from town.local14 import SEED, SIZE, conditional_schema, session_for
from town.policy import fingerprint, validate
from town.server import Archive


class FoodPilot(unittest.TestCase):
    def test_uses_previous_deficit_and_does_not_discard_on_target_drop(self):
        self.assertEqual(resilience.target_stock([100] + [0] * 14), 0)
        self.assertEqual(resilience.target_stock([1] + [0] * 13), 1)
        w = engine.create(10, 42, POLICIES["按需仓"])
        w.update(fund=50, day=1)
        supplier = w["people"][0]
        supplier.update(balance=[], sales=0)
        people = w["people"][1:3]
        for p in people:
            p.update(ordering=True, pantry=0, food=0, reasoning=[])

        def market(clients, count):
            return resilience.distribute(
                w, clients, [supplier] * count, random.Random(4), engine.transfer
            )

        self.assertEqual(market(people, 0)["reserveTarget"], 0)
        w["day"] = 2
        self.assertEqual(market([], 20)["reserveStored"], 6)
        self.assertEqual(w["fund"], 38)
        w["day"] = 3
        third = market([], 20)
        self.assertEqual((third["reserveTarget"], third["reserveClose"]), (3, 6))
        w["day"] = 4
        self.assertEqual(market(people, 0)["reserveReleased"], 2)
        w["day"] = 6
        self.assertEqual(market([], 0)["reserveExpired"], 4)
        self.assertEqual(w["fund"], 38)

    def test_requires_reserve(self):
        archive = Archive(":memory:")
        self.addCleanup(archive.db.close)
        with self.assertRaisesRegex(ValueError, "按需补库"):
            archive.view(
                dict(action="new", n=10, seed=1, cfg=dict(adaptive_reserve=True))
            )
        with self.assertRaisesRegex(ValueError, "按需补库"):
            archive.view(
                dict(action="fork", id=1, day=0, cfg=dict(adaptive_reserve=True))
            )

    def test_conditional_menu_preserves_validation(self):
        allowed = {"pool": ["合作", "独立"]}
        data = {
            "选项": {"job1": "工作", "meet2": "会面", "pass": "跳过"},
            "附加选项": allowed,
        }
        variants = conditional_schema(data)["oneOf"]
        choices = {
            pick: v["properties"]
            for v in variants
            for pick in v["properties"]["pick"]["enum"]
        }
        self.assertEqual(set(choices), set(data["选项"]))
        self.assertIn("message", choices["meet2"])
        self.assertNotIn("message", choices["job1"])
        self.assertNotIn("pool", choices["pass"])
        with self.assertRaises(ValueError):
            validate('{"pick":"job1","message":"hi"}', data["选项"], allowed)

    def test_local_transcripts_replay_without_network(self):
        root = Path(__file__).parent
        folder = (
            root / "results/audit14"
            if (root / "results/audit14").is_dir()
            else root / "runs/audit14"
        )
        for name in ("local", "conditional"):
            with self.subTest(name=name):
                data = json.loads((folder / (name + ".json")).read_text("utf8"))
                session = session_for(replay=folder / (name + ".jsonl"))
                w = engine.create(SIZE, SEED)
                for day in data["days"]:
                    engine.advance(w, decisions=session)
                    self.assertEqual(fingerprint(w), day["hash"])
                self.assertEqual(session.used, set(session.log))
                self.assertEqual(len(session.used), data["totals"]["decisions"])
