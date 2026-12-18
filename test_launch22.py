import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from town import admit21, batch21, engine, launch21, meter21, probes21, server
from town.policy import fingerprint


class LaunchTest(unittest.TestCase):
    def test_action_ids_do_not_change_the_system_instruction(self):
        from town.cognition17 import Presentation
        from town.format22 import clarify

        def prompt(codes):
            mapping = dict(zip(codes, ("pass", "friend0", "vote"), strict=True))
            messages = [{"content": ""}, {"content": '{"附加选项":{"outing":["散步"]}}'}]
            view = clarify(Presentation(messages, mapping, 256), "social")
            return view.messages[0]["content"]

        self.assertEqual(prompt(["223", "419", "875"]), prompt(["771", "324", "105"]))

    @classmethod
    def setUpClass(cls):
        cls.plan = admit21.plan21()
        cls.paid = cls.plan["models"][3]["model"]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "local.sqlite"
        self.j = meter21.Journal(self.path, {"id": "test"})
        self.addCleanup(self.j.db.close)

    def test_budget_cache_and_route(self):
        meter = meter21.Meter(self.j, self.plan, 0.005, launch21.simulated, True)
        msgs = [{"content": "A"}, {"content": "B"}]
        self.assertEqual(meter("x", self.paid, msgs), "{}")
        self.assertEqual(meter("x", self.paid, msgs), "{}")
        self.assertEqual(
            self.j.db.execute("SELECT count(*) FROM calls").fetchone()[0], 1
        )
        with self.assertRaises(ValueError):
            meter("x", self.paid, [])
        with self.assertRaises(ValueError):
            meter21.Meter(self.j, self.plan, 0.000001, launch21.simulated, True)(
                "another", self.paid, msgs
            )
        with self.assertRaises(ValueError):
            meter21.Meter(self.j, self.plan, float("nan"), launch21.simulated, True)
        with self.assertRaises(ValueError):
            meter21.Journal(self.path, {"id": "other"})

    def test_halt_and_unresolved(self):
        sender = lambda r, b: dict(error="HTTP 401", halt=True)
        meter = meter21.Meter(self.j, self.plan, 1, sender, True)
        with self.assertRaisesRegex(ValueError, "401"):
            meter("key", self.paid, [])
        with self.assertRaisesRegex(ValueError, "401"):
            meter("next", self.paid, [])
        with self.j.db:
            self.j.db.execute("UPDATE calls SET reply=NULL")
        with self.assertRaisesRegex(ValueError, "未知"):
            meter21.Journal(self.path, {"id": "test"})

    def test_probes(self):
        w = engine.create(100, 1234)
        for day, count in ((0, 1), (1, 0), (30, 1), (90, 11), (180, 15), (360, 15)):
            w["day"] = day
            before = fingerprint(w)
            asks = list(probes21.probes(w, w["people"][0], 0))
            self.assertEqual(len(asks), count)
            self.assertEqual(fingerprint(w), before)
        self.assertEqual(probes21.parsed('{"接受":false}', "配对1")[0], "有效")
        self.assertEqual(probes21.parsed("{}", "配对1")[0], "跳过")
        self.assertEqual(probes21.parsed('{"接受":1}', "配对1")[0], "无效")

    def test_formal_with_fake_transport_and_resume(self):
        meter = meter21.Meter(self.j, self.plan, 5, launch21.simulated, True)
        with patch.dict(launch21.STAGES, formal=([2181, 2182], 1)):
            launch21.simulate("formal", self.plan, self.j, meter)
            cost = meter.spent
            launch21.simulate("formal", self.plan, self.j, meter)
            self.assertEqual(cost, meter.spent)
        self.assertEqual(self.j.latest(2)["day"], 1)
        for (blob,) in self.j.db.execute("SELECT surveys FROM decisions WHERE day=0"):
            self.assertEqual(len(server.unpack(blob)), 100)

    def test_replay(self):
        with ThreadPoolExecutor(6) as pool:
            w = engine.create(100, 210701)
            self.j.checkpoint(1, w, {}, {})
            expected = None
            for replay in (False, True):
                send = (
                    (lambda r, b: self.fail("duplicate"))
                    if replay
                    else launch21.simulated
                )
                meter = meter21.Meter(self.j, self.plan, 5, send, True)
                other = self.j.latest(1)
                s = batch21.Session(100, 210701, self.plan, pool, meter)
                engine.advance(other, decisions=s)
                if replay:
                    self.assertEqual(other, expected)
                else:
                    expected = other
            self.j.checkpoint(1, other, s.log, {})
            self.assertEqual(len(set(s.routes)), 5)
            self.assertTrue(all(s.routes.count(m) == 20 for m in s.routes))
            self.assertTrue(
                all("扁平JSON" in r["messages"][0]["content"] for r in s.log.values())
            )

    def test_gates(self):
        with (
            patch("sys.argv", ["launch21", "formal"]),
            self.assertRaisesRegex(ValueError, "启动标志"),
        ):
            launch21.main()
        with (
            patch("sys.argv", ["launch21", "formal", "--budget", "10"]),
            self.assertRaises(ValueError),
        ):
            launch21.main()
