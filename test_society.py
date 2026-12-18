import json
import random
import tempfile
import unittest
from pathlib import Path

from town import engine, industry, observer, society
from town.community import CommunitySession
from town.parity import compare
from town.policy import Session
from town.server import Archive


class SharedWorld(unittest.TestCase):
    def test_parity(self):
        self.assertEqual(compare(7, 20)["externalCalls"], 0)

    def test_zero_inventory_and_unfunded_public_orders(self):
        w = engine.create(10)
        p = w["people"][0]
        p.update(
            hours=0,
            pantry=0,
            food=0,
            impulse=0,
            shopping="外卖",
            ordering=True,
            sick=False,
        )
        engine.consume(w, [p], random.Random(1))
        self.assertEqual((p["cash"], p["food"], w["fund"]), (100, 0, 0))
        w.update(
            day=1,
            market=dict(sold=0, supply=0, ownUse=0, waste=0),
            serviceOrders={"餐饮": [[1, 1]]},
        )
        industry.supply(w)
        industry.shop(w, [p])
        self.assertEqual(
            (p["cash"], p["food"], w["industry"]["餐饮"]["unused"]), (100, 0, 1)
        )

    def test_no_model_feedback_or_unearned_profile(self):
        w = engine.create(10, 55)
        p = w["people"][0]
        p.update(role="UNSEEN", identity=86, group={"test": 37})

        def answer(route, messages):
            self.assertNotIn("UNSEEN", str(messages))
            data = json.loads(messages[1]["content"])
            fields = dict(pick="pass")
            if "profile" in data["附加选项"]:
                fields.update(
                    satisfaction=0,
                    profile=[3] * 9,
                    reflection="在想下个月的生活。",
                    goal="自由时间",
                )
            return json.dumps(fields, ensure_ascii=False)

        session = CommunitySession(10, 55, answer)
        engine.advance(w, decisions=session)
        self.assertEqual(observer.portrait(p)["exploratory"], "????")
        self.assertEqual(observer.metrics(w)["reported"], 0)
        self.assertEqual(p["goal"], "自由时间")
        self.assertEqual(p["identity"], 86)
        self.assertFalse(w["market"]["sold"])
        self.assertTrue(any(r["kind"] == "reflection" for r in observer.evidence(w)))
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "answers.jsonl"
            session.write(file)
            replay = engine.create(10, 55)
            replay["people"][0].update(role="UNSEEN", identity=86, group={"test": 37})
            engine.advance(replay, decisions=CommunitySession(10, 55, replay=file))
            self.assertEqual(w, replay)

    def test_invalid_score_cannot_spend(self):
        w = engine.create(10, 99)
        session = Session(
            10, 99, lambda *_: '{"pick":"pass","satisfaction":true,"extra":"床垫"}'
        )
        engine.advance(w, decisions=session)
        self.assertEqual(observer.metrics(w)["reports"], 0)
        self.assertTrue(all(not p.get("bed") for p in w["people"]))
        self.assertTrue(all(r["status"] == "fallback" for r in session.log.values()))

    def test_mutual_family_decisions_and_birth(self):
        w = engine.create(10)
        a, b = w["people"][:2]
        for p in (a, b):
            p.update(impulse=0, hours=0)
        w.update(day=1, evidence=[])

        def meet(left, right):
            society.settle_pair(w, a, b, (left, ""), (right, ""))

        meet("friend", "friend")
        meet("date", "meet")
        self.assertIsNone(a["partner"])
        meet("date", "date")
        w["day"] += 1
        meet("date", "date")
        self.assertEqual(a["partner"], 1)
        meet("home", "home")
        w["day"] += 50
        meet("child", "meet")
        self.assertIsNone(a["expect"])
        meet("child", "child")
        self.assertEqual(a["expect"], w["day"] + 270)
        w["day"] = a["expect"]
        engine.families(w, [a, b], random.Random(2))
        self.assertEqual(w["people"][-1]["parents"], [0, 1])
        self.assertTrue(society.kin(w["people"][-1], b))

    def test_voluntary_council(self):
        w = engine.create(10)
        w.update(day=4, evidence=[])
        a, b, c = w["people"][:3]
        for p in (a, b, c):
            p.update(impulse=0)
        society.council(w, a, "found0")
        for p in (b, c):
            society.council(w, p, "join" + a["club"])
        society.council(w, a, "vote")
        society.collect(w)
        self.assertEqual(w["fund"], 0)
        for p in (a, c):
            society.council(w, p, "vote")
        society.collect(w)
        self.assertEqual((a["cash"], b["cash"], c["cash"], w["fund"]), (98, 100, 98, 4))
        self.assertEqual(observer.metrics(w)["joint"], 1)

    def test_exposure_matching_excludes_unequal_histories(self):
        w = engine.create(10)
        options = [[1, "自营", 0, False, False], [2, "受雇", 1, False, False]]
        w["evidence"] = [
            dict(
                kind="choice",
                actor=0,
                prior="受雇",
                source="valid",
                slot="social",
                pick="meet1",
                peers=options,
                menu=["meet0", "meet1"],
            )
        ]
        self.assertFalse(list(observer.evidence(w)))
        options[0][2] = 1
        self.assertEqual(next(observer.evidence(w))["available"], 0.5)

    def test_day_zero_and_historical_boundary(self):
        db = Archive(":memory:")
        try:
            self.assertTrue(db.get(1, 0)["cfg"]["civic"])
            old = db.add(engine.legacy(10))
            self.assertFalse(db.view(dict(id=old))["survey"])
            with self.assertRaises(ValueError):
                db.view(dict(id=old, day=0, action="fork", cfg={"civic": True}))
            db.step(1, 0, 2)
            self.assertIn("农业", db.view({"id": 1})["sectors"])
        finally:
            db.db.close()
