"""Offline failures, restart accounting and decision summaries for long runs."""

import http.client
import io
import json
import ssl
import tempfile
import unittest
import urllib.error
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from town import (
    admit21,
    launch21,
    launch27,
    launch28,
    launch30,
    meter21,
    probes21,
    routes16,
    server,
    watch27,
)


class TransportAndAccounting(unittest.TestCase):
    def setUp(self):
        scratch = launch21.ROOT / "tmp"
        scratch.mkdir(exist_ok=True)
        folder = tempfile.TemporaryDirectory(prefix="transport35-", dir=scratch)
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "study.sqlite"
        self.plan = admit21.plan21()
        self.route = next(
            r for r in self.plan["models"] if r["service"] == "OpenRouter"
        )
        self.model = self.route["model"]
        self.messages = [{"role": "system", "content": "offline"}]

    def test_partial_body_has_its_own_receipt_and_restart_reuses_the_success(self):
        response = {
            "model": self.model,
            "provider": routes16.PROVIDERS[self.route["provider"]],
            "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 2},
        }
        key = "210801/1/0/work/1"
        journal = meter21.Journal(self.path, {})

        def send(route, body):
            return routes16.submit(route, body, "offline")

        with (
            closing(journal.db),
            patch.object(routes16.urllib.request, "build_opener") as opener,
        ):
            opener.return_value.open.side_effect = [
                http.client.IncompleteRead(b"private body"),
                http.client.BadStatusLine("no valid status"),
                io.BytesIO(json.dumps(response).encode()),
            ]
            meter = launch28.ReliableMeter(journal, self.plan, 5, send, True)
            self.assertEqual(meter(key, self.model, self.messages), "{}")
            rows = journal.db.execute(
                "SELECT k,digest,fee,reply FROM calls ORDER BY rowid"
            ).fetchall()
            self.assertEqual(
                [r[0] for r in rows], [key, key + "/net/1", key + "/net/2"]
            )
            self.assertEqual(len({r[1] for r in rows}), 1)
            self.assertEqual(server.unpack(rows[0][3]), {"error": "IncompleteRead"})
            self.assertEqual(server.unpack(rows[1][3]), {"error": "BadStatusLine"})
            self.assertAlmostEqual(meter.spent, sum(r[2] for r in rows))
        journal = meter21.Journal(self.path, {})
        with closing(journal.db):
            resumed = launch28.ReliableMeter(journal, self.plan, 5, self.fail, True)
            self.assertEqual(resumed(key, self.model, self.messages), "{}")
            self.assertAlmostEqual(resumed.spent, meter.spent)
            self.assertEqual(
                journal.db.execute("SELECT count(*) FROM calls").fetchone()[0], 3
            )

    def test_unknown_dispatch_cannot_be_resent_and_budget_blocks_before_dispatch(self):
        journal = meter21.Journal(self.path, {})
        with closing(journal.db):
            limited = launch28.ReliableMeter(journal, self.plan, 1e-9, self.fail, True)
            with self.assertRaisesRegex(ValueError, "预算保护线"):
                limited("key", self.model, self.messages)
            self.assertIsNone(journal.db.execute("SELECT 1 FROM calls").fetchone())

            def interrupted(route, body):
                raise RuntimeError("process interrupted")

            meter = launch28.ReliableMeter(journal, self.plan, 5, interrupted, True)
            with self.assertRaisesRegex(ValueError, "核对在途记录"):
                meter("key", self.model, self.messages)
        with self.assertRaisesRegex(ValueError, "禁止重发"):
            meter21.Journal(self.path, {})

    def test_protocol_errors_and_health_checks(self):
        with patch.object(routes16.urllib.request, "build_opener") as opener:
            for error, retry in [
                (urllib.error.HTTPError("offline", 408, "", {}, None), True),
                (urllib.error.HTTPError("offline", 403, "", {}, None), False),
                (urllib.error.URLError(ssl.SSLCertVerificationError()), False),
                (http.client.LineTooLong("header"), False),
            ]:
                with self.subTest(error=error):
                    opener.return_value.open.side_effect = error
                    receipt = routes16.request(self.route, self.messages, "offline")
                    self.assertEqual(receipt["error"] in watch27.TRANSIENT, retry)
                    self.assertEqual(receipt["halt"], not retry)
            opener.return_value.open.side_effect = http.client.BadStatusLine("offline")
            self.assertFalse(watch27.online())

    def test_survey_baselines_restart_and_final_survey_counts(self):
        journal = meter21.Journal(self.path, {})
        with closing(journal.db), ThreadPoolExecutor(2) as pool:
            meter = launch28.ReliableMeter(
                journal, self.plan, 10, launch21.simulated, True
            )
            launch27.initialize(journal, self.plan, meter, launch30.SETTINGS)
            restart = launch28.ReliableMeter(journal, self.plan, 10, self.fail, True)
            launch27.initialize(journal, self.plan, restart, launch30.SETTINGS)
            self.assertAlmostEqual(restart.spent, meter.spent)
            w = journal.latest(1)
            w["day"] = 1080
            routes = launch21.batch21.AgentSession(
                100, w["seed"], plan=self.plan
            ).routes
            surveys = probes21.collect(w, routes[:1], pool, meter)
            self.assertEqual(len(surveys["0"]), 15)
            journal.checkpoint(1, w, {}, surveys)
            summary = launch21.summarize(journal, "formal", self.plan)
            self.assertEqual(summary["天数"], [1080, 0])
            self.assertEqual(sum(c["问卷题数"] for c in summary["模型"].values()), 215)
            self.assertEqual(sum(c["问卷请求"] for c in summary["模型"].values()), 215)
            self.assertEqual(summary["模型"][routes[0]]["问卷/跳过"], 55)

    def test_summary_does_not_count_subsequent_phases_or_withdrawals_as_new_choices(
        self,
    ):
        counts = Counter()
        row = {
            "key": "210801/1/0/social",
            "status": "valid",
            "result": ["pass", ""],
            "attempts": [{"raw": "{}"}],
            "phases31": [
                {"phase": phase, "attempt": i}
                for phase in ("action", "target")
                for i in (1, 2)
            ],
        }
        launch21.count_decision(counts, row)
        row["confirmation33"] = {
            "scope34": {"attempts": [{}, {}]},
            "checks": [{"field": "social", "decision": "撤回", "attempts": [{}, {}]}],
        }
        launch21.count_decision(counts, row)
        self.assertEqual(counts["重试"], 6)
        self.assertEqual(counts["复核重试"], 2)
        self.assertEqual(counts["主动放弃"], 0)
        self.assertEqual(counts["选对象时撤回"], 1)
        self.assertEqual(counts["复核后未执行主行动"], 1)
        del row["confirmation33"], row["phases31"]
        row["answerNumber"] = 3
        launch21.count_decision(counts, row)
        self.assertEqual(counts["重试"], 8)
        self.assertEqual(counts["主动放弃"], 1)
