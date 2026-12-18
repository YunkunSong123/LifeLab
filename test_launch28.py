import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from town import admit21, cognition17, launch21, launch28, meter21, policy, server


class StrictDecisionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.plan = admit21.plan21()
        self.journal = meter21.Journal(self.folder / "study.sqlite", {})
        self.addCleanup(self.journal.db.close)
        self.model = self.plan["models"][0]["model"]
        self.messages = [
            {"role": "system", "content": "offline"},
            {"role": "user", "content": "test"},
        ]

    def test_market_choice(self):
        view = cognition17.Presentation([], {"454": "1", "717": "pass"}, 256)
        choices = {"1": "one", "pass": "skip"}
        normalize = launch28.normalize
        raw = normalize(view, '{"pick":"454","extra":""}', choices, {})
        self.assertEqual(json.loads(raw), {"pick": "454"})
        self.assertEqual(policy.validate(view.decode(raw), choices, {}), ("1", ""))
        for invalid in (
            '{"pick":"454","extra":"other"}',
            '{"pick":"999"}',
            '{"pick":"717","pick":"454"}',
            "{}",
        ):
            with self.assertRaises(ValueError):
                normalize(view, invalid, choices, {})
        self.assertEqual(
            normalize(view, '{"pick":"717"}', choices, {}), '{"pick":"717"}'
        )

    def test_network_preserves_body_and_receipts(self):
        requests = []

        def send(route, body):
            requests.append(body)
            if len(requests) < 3:
                return {"error": "URLError"}
            return launch21.simulated(route, body)

        meter = launch28.ReliableMeter(self.journal, self.plan, 5, send, True)
        self.assertEqual(meter("a", self.model, self.messages), "{}")
        self.assertEqual(requests, [requests[0]] * 3)
        spent = meter.spent
        replay = launch28.ReliableMeter(self.journal, self.plan, 5, self.fail, True)
        self.assertEqual(replay("a", self.model, self.messages), "{}")
        self.assertEqual(replay.spent, spent)

    def test_persistent_bad_answer_no_pass(self):
        session = launch28.StrictSession.__new__(launch28.StrictSession)
        from types import SimpleNamespace

        view = cognition17.Presentation([], {"454": "1"}, 256)
        session.context = SimpleNamespace(key="a", validation=(view, {"1": "one"}, {}))
        session.send = lambda *args: "{}"
        with self.assertRaisesRegex(ValueError, "连续无效"):
            session.request(self.model, self.messages, 256)

    def test_two_worlds_after_outage(self):
        count = 0

        def send(route, body):
            nonlocal count
            count += 1
            if count <= 25:
                return {"error": "URLError"}
            return launch21.simulated(route, body)

        with patch.dict(launch21.STAGES, formal=([210801, 210802], 1)):
            meter = launch28.ReliableMeter(self.journal, self.plan, 5, send, True)
            with self.assertRaisesRegex(ValueError, "连续传输失败"):
                launch28.simulate(self.journal, self.plan, meter)
            retry = launch28.ReliableMeter(
                self.journal, self.plan, 5, launch21.simulated, True
            )
            launch28.simulate(self.journal, self.plan, retry)
            for arm in (1, 2):
                self.assertEqual(self.journal.latest(arm)["day"], 1)
            for (blob,) in self.journal.db.execute(
                "select log from decisions where day=1"
            ):
                self.assertTrue(
                    all(r["status"] == "valid" for r in server.unpack(blob).values())
                )
            before = retry.spent
            launch28.simulate(self.journal, self.plan, retry)
            self.assertEqual(before, retry.spent)

    def test_recovery_loop(self):
        from town import watch27

        original = launch28.ReliableMeter

        def offline(journal, plan, limit, submit):
            return original(journal, plan, limit, submit, True)

        def send(route, body):
            if not (self.folder / "online").exists():
                return {"error": "URLError"}
            return launch21.simulated(route, body)

        def connected():
            (self.folder / "online").touch()
            return True

        run_dir = self.folder / "restart"
        run_dir.mkdir()
        with (
            patch.object(launch28, "FOLDER", run_dir),
            patch.object(launch28, "ReliableMeter", offline),
            patch.object(watch27, "online", connected),
            patch.object(launch28.time, "sleep") as wait,
            patch.dict(launch21.STAGES, formal=([210801, 210802], 1)),
        ):
            launch28.run(self.plan, {"stage": "test"}, 5, send)
            wait.assert_called_once_with(30)
            summary = json.loads((run_dir / "summary.json").read_text("utf8"))
            self.assertEqual(summary["天数"], [1, 1])
