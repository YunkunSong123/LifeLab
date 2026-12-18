import json
import random
import tempfile
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from town import branches, engine
from town.clockwork import gather
from town.policy import MODELS, Session, assignment, validate


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.w = engine.create(5, 17)
        self.w["day"] = 1
        self.p = self.w["people"][0]
        for p in self.w["people"]:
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

    def test_assignment_and_leakage(self):
        self.assertEqual(Counter(assignment(100, 7)), {k: 20 for k in MODELS})
        self.assertNotEqual(assignment(100, 7), assignment(100, 8))
        marker = "forbidden-984"
        for name in (
            "role",
            "identity",
            "group",
            "diary",
            "chat",
            "goal",
            "traits",
            "belief",
            "signals",
        ):
            self.p[name] = marker
        seen = []

        def transport(route, messages):
            seen.append(json.dumps(messages))
            return '{"pick":"pass"}'

        s = Session(5, 17, transport)
        for _ in range(2):
            s.ask(self.w, self.p, 1080, "social", {"meet": "walk"})
        self.assertEqual(len(seen), 1)
        self.assertNotIn(marker, seen[0])
        self.assertFalse(any(m in seen[0] for m in MODELS))
        self.p["cash"] += 1
        with self.assertRaises(ValueError):
            s.ask(self.w, self.p, 1080, "social", {"meet": "walk"})

    def test_bad_response_cannot_spend_or_consent(self):
        for raw in (
            '{"pick":"buy"}',
            '{"pick":"pass","message":"hi"}',
            '{"pick":"pass","cash":100}',
            "[]",
            "x",
        ):
            with self.assertRaises(ValueError):
                validate(raw, {"pass": "pass"})
        self.p["busy"] += 5
        with self.assertRaises(ValueError):
            Session(5, 17).ask(self.w, self.p, 1080, "social", {})

    def test_withdrawal_before_commit_and_mutual_consent(self):
        pair = self.w["people"][:2]
        answers = iter(['{"pick":"meet","message":"hello"}', '{"pick":"pass"}'])
        s = Session(5, 17, lambda *_: next(answers))
        gather(self.w, pair, 1080, random.Random(7), s)
        self.assertTrue(all(p["meet"] is None and not p.get("letters") for p in pair))
        self.w["day"] += 1
        s = Session(5, 17, lambda *_: '{"pick":"meet","message":"hello"}')
        gather(self.w, pair, 1080, random.Random(7), s)
        self.assertTrue(
            all(p["meet"] is not None and p["letters"][0][-1] == "hello" for p in pair)
        )

    def test_pending_consent_can_be_revoked(self):
        pair = self.w["people"][:2]

        def answer(*_):
            if s.log:
                first = int(next(iter(s.log)).split("/")[2])
                s.withdraw(self.w, first)
            return '{"pick":"meet","message":"hello"}'

        s = Session(5, 17, answer)
        gather(self.w, pair, 1080, random.Random(7), s)
        self.assertTrue(all(p["meet"] is None and not p.get("letters") for p in pair))
        with self.assertRaises(ValueError):
            s.withdraw(self.w, 0)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "record"
            s.write(path)
            replay = Session(5, 17, replay=path)
            gather(self.w, pair, 1080, random.Random(7), replay)
            self.assertTrue(all(p["meet"] is None for p in pair))

    def test_concurrent_requests_with_duplicate_actor(self):
        barrier = Barrier(2)
        calls = []

        def answer(*_):
            calls.append(1)
            barrier.wait(timeout=5)
            return '{"pick":"pass"}'

        session = Session(5, 17, answer)

        def ask(i):
            return session.ask(self.w, self.w["people"][i], 1080, "social", {})

        with ThreadPoolExecutor(max_workers=3) as pool:
            self.assertEqual(list(pool.map(ask, [0, 1, 0])), [("pass", "")] * 3)
        self.assertEqual(len(calls), 2)

    def test_missing_replay_is_not_replaced_by_new_answers(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "empty"
            path.write_text("", encoding="utf8")
            s = Session(5, 17, transport=lambda *_: self.fail(), replay=path)
            with self.assertRaises(ValueError):
                s.ask(self.w, self.p, 1080, "social", {})

    def test_retries_do_not_duplicate_payments(self):
        def run(fail_once):
            called = 0

            def respond(route, messages):
                nonlocal called
                called += 1
                if called == 1 and fail_once:
                    raise TimeoutError()
                menu = json.loads(messages[1]["content"])["选项"]
                return json.dumps(
                    {
                        "pick": next(
                            (k for k in menu if k.startswith("job") or k == "1"), "pass"
                        )
                    }
                )

            w = engine.create(10, 19)
            engine.advance(w, decisions=Session(10, 19, respond))
            return w, called

        normal, calls = run(False)
        retry, attempts = run(True)
        self.assertEqual(calls + 1, attempts)
        self.assertEqual(normal, retry)
        self.assertTrue(any(t[-1] == "商品交易" for t in normal["ledger"]))

    def test_all_decline_means_no_discretionary_purchases(self):
        w = engine.create(10, 20)
        engine.advance(w, decisions=Session(10, 20, lambda *_: '{"pick":"pass"}'))
        self.assertEqual(w["market"]["sold"], 0)
        self.assertTrue(all(not p["hours"] and not p.get("meet") for p in w["people"]))

    def test_sharing_is_conservative_and_does_not_take_from_a_minor(self):
        a, b, child = self.w["people"][:3]
        a.update(partner=1, saved_food=4)
        b.update(partner=0, saved_food=0)
        child.update(parents=[0, 1], age=1, saved_food=0)
        self.assertEqual(branches.share_portions(self.w, [a, b, child]), 2)
        self.assertEqual([p["saved_food"] for p in (a, b, child)], [2, 1, 1])
        child["saved_food"] = 8
        a["saved_food"] = b["saved_food"] = 0
        self.assertEqual(branches.share_portions(self.w, [a, b, child]), 0)

    def test_grace_period_does_not_extend_term(self):
        self.p["contract"] = [2, 3, 8]
        self.assertTrue(branches.preserve(self.w, self.p))
        self.w["day"] = 2
        self.assertFalse(branches.preserve(self.w, self.p))
        self.w["day"] = 4
        self.assertFalse(branches.preserve(self.w, self.p))
        self.assertEqual(self.p["contract"], [2, 3, 8])
