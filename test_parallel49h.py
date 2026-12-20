"""Exercise actual dispatch lanes with isolated local submissions only."""

import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from offline_fixtures import dispatch_spec
from town import admit21, launch28, meter21, routes16, server
from town.v49c import transport
from town.v49c.limits import QWEN
from town.v49e import feather, probe
from town.v49h import concurrency, study


class ParallelDispatch(unittest.TestCase):
    def setUp(self):
        self.spec = dispatch_spec()
        self.spec["parallel49h"] = concurrency.schedule(self.spec)
        plan = dict(
            admit21.plan21(),
            models=[
                dict(r, input_reserve=routes16.SOCIAL_INPUT)
                for r in self.spec["models"]
            ],
        )
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(study.runtime(self.spec, folder))
        self.journal = meter21.Journal(folder / "study.sqlite", self.spec)
        self.db = self.enterContext(closing(self.journal.db))
        self.meter = launch28.ReliableMeter(
            self.journal, plan, 100, self.submit, offline=True
        )

    def submit(self, route, body):
        self.assertEqual(route["service"], feather.SERVICE)
        self.assertNotIn("max_tokens", body)
        self.barrier.wait(timeout=5)
        return {
            "model": QWEN,
            "provider": feather.SERVICE,
            "input": 90,
            "output": 2,
            "cost": 0.00002,
            "finish": "stop",
            "raw": "{}",
        }

    def test_all_residents_in_flight_and_replay_has_no_new_cost(self):
        assignments = self.spec["assignments"]["210801"]
        tasks = [(i,) for i, m in enumerate(assignments) if m == QWEN]
        self.assertEqual(len(tasks), 20)
        self.assertEqual(self.spec["parallel49h"]["pool"], 35)
        self.barrier = Barrier(20)

        def send(task):
            self.meter(f"210801/345/{task[0]}/work/1", QWEN, probe.messages(0))
            return task

        with launch28.ThreadPoolExecutor(16) as pool:
            queues = transport.ModelQueues(pool, assignments, self.meter)
            self.assertEqual(queues.map(send, tasks), tasks)
            billed = self.meter.spent
            self.meter.submit = lambda *args: self.fail("重发")
            self.assertEqual(queues.map(send, tasks), tasks)
            self.assertEqual(billed, self.meter.spent)
        calls = [
            server.unpack(b) for (b,) in self.db.execute("SELECT reply FROM calls")
        ]
        self.assertEqual(len(calls), 20)
        self.assertEqual(max(r["parallel49h"]["outstandingAfter"] for r in calls), 19)
        self.assertEqual(self.meter.paces[QWEN].outstanding, 0)

    def test_backoff_survives_other_inflight_completions_and_restores(self):
        pace = self.meter.paces[QWEN]
        now = time.monotonic()
        pace.dispatched(now)
        pace.dispatched(now)
        error = {
            "error": "HTTP 429",
            "limit49c": {"dimension": "unknown", "retryAfter": 90},
        }
        pace.received(QWEN, error, now + 1, 1)
        success = {"input": 8000, "output": 400}
        pace.received(QWEN, success, now + 2, 2)
        self.assertTrue(pace.recovering)
        self.assertGreaterEqual(pace.ready, now + 91)
        restored = concurrency.ParallelPace.for_model(QWEN)
        restored.restore((0, 0, server.pack(success)), time.time(), now)
        self.assertGreater(restored.ready, now + 88)
        for n in range(6):
            t = pace.ready + 1
            pace.dispatched(t)
            pace.received(QWEN, success, t + 1, 1)
        self.assertFalse(pace.recovering)
        self.assertEqual(pace.interval, 0)
        self.assertLessEqual(pace.ready, t + 1)

    def test_budget_protection_precedes_dispatch(self):
        self.meter.limit = 0.01
        with self.assertRaisesRegex(ValueError, "预算保护"):
            self.meter("210801/345/1/work/1", QWEN, probe.messages(0))
        self.assertEqual(self.db.execute("SELECT count(*) FROM calls").fetchone()[0], 0)

    def test_reject_insufficient_capacity(self):
        with (
            patch.object(feather, "key", return_value="local"),
            patch.object(
                feather,
                "metadata",
                side_effect=[{"concurrency": 19}, {"concurrency_cost": 1}],
            ),
            self.assertRaisesRegex(ValueError, "并发额度"),
        ):
            concurrency.check_capacity(self.spec)
