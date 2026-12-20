"""Regression coverage for the full OpenRouter fan-out and cooldown."""

import tempfile
import unittest
from collections import Counter
from contextlib import closing
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from offline_fixtures import dispatch_spec
from town import admit21, launch28, meter21, routes16, server
from town.v49c import transport
from town.v49c.limits import QWEN
from town.v49e import probe
from town.v49i.concurrency import AdaptivePace
from town.v49j import concurrency, glm, study


class RouterDispatch(unittest.TestCase):
    def test_all_five_models_share_pool_without_repeating_decisions(self):
        spec = dispatch_spec()
        concurrency.configure(spec)
        assignments = spec["assignments"]["210801"]
        models = Counter(assignments)
        tasks = [(i,) for i, m in enumerate(assignments) if m in models]
        self.assertEqual(len(tasks), 100)
        self.assertEqual(spec["parallel49h"]["pool"], 100)
        barrier = Barrier(100)
        plan = dict(
            admit21.plan21(),
            models=[
                dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in spec["models"]
            ],
        )
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(study.runtime(spec, folder))
        journal = meter21.Journal(folder / "study.sqlite", spec)
        db = self.enterContext(closing(journal.db))

        def submit(route, body):
            self.assertEqual(
                route["service"],
                "OpenRouter"
                if route["model"] in spec["router49j"]["workers"]
                else "Featherless",
            )
            self.assertEqual(
                body["model"], glm.WIRE if glm.active(route) else route["model"]
            )
            self.assertNotIn("max_tokens", body)
            barrier.wait(timeout=10)
            call = {
                "model": route["model"],
                "provider": routes16.PROVIDERS[route["provider"]],
                "input": 80,
                "output": 2,
                "cost": 0.00002,
                "finish": "stop",
                "raw": "{}",
            }
            return dict(call, wireModel49j=glm.WIRE) if glm.active(route) else call

        meter = launch28.ReliableMeter(journal, plan, 100, submit, offline=True)
        self.assertIsInstance(meter.paces[QWEN], AdaptivePace)
        self.assertEqual(meter.paces["THUDM/GLM-4-9B-0414"].minimum, 0)

        def send(task):
            i = task[0]
            meter(f"210801/361/{i}/work/1", assignments[i], probe.messages(0))
            return task

        with launch28.ThreadPoolExecutor(16) as pool:
            queues = transport.ModelQueues(pool, assignments, meter)
            self.assertEqual(queues.map(send, tasks), tasks)
            spent = meter.spent
            meter.submit = lambda *_: self.fail("重复发送已确认请求")
            self.assertEqual(queues.map(send, tasks), tasks)
            self.assertEqual(meter.spent, spent)
        peaks = Counter()
        for model, blob in db.execute("SELECT model,reply FROM calls"):
            call = server.unpack(blob)
            key = (
                "router49j" if model in spec["router49j"]["workers"] else "parallel49h"
            )
            peaks[model] = max(peaks[model], call[key]["outstandingAfter"] + 1)
            self.assertEqual(call["pace49c"]["interval"], 0)
        self.assertEqual(peaks, models)

    def test_one_backoff_for_parallel_failures_and_longer_retry_after(self):
        pace = concurrency.RouterPace(0, 0)
        for _ in range(8):
            pace.dispatched(10)
        for n in (1, 2, 90, 3, 1, 0, 0, 0):
            call = {
                "error": "HTTP 429",
                "limit49c": {"dimension": "unknown", "retryAfter": n},
            }
            with patch("time.time", return_value=1000):
                pace.received("router", call, 15, 5)
            self.assertEqual(call["pace49c"]["interval"], 2)
        self.assertEqual(pace.failures, 1)
        self.assertEqual(pace.blocked_until, 105)
        self.assertTrue(pace.recovering)
        self.assertEqual(call["pace49c"]["nextAt"], 1090)
        restored = concurrency.RouterPace(0, 0)
        restored.restore((995, 5, server.pack(call)), 1010, 25)
        self.assertEqual(restored.blocked_until, 105)
        self.assertEqual(restored.interval, 2)
        for i in range(6):
            start = 105 + 2 * i
            self.assertEqual(restored.ready, start)
            self.assertTrue(restored.recovering)
            restored.dispatched(start)
            restored.received("router", {}, start + 1, 1)
        self.assertFalse(restored.recovering)
        self.assertEqual(restored.interval, 0)

    def test_late_success_and_next_independent_failure(self):
        pace = concurrency.RouterPace(0, 0)
        for _ in range(3):
            pace.dispatched(10)
        rejection = {
            "error": "HTTP 429",
            "limit49c": {"dimension": "RPM", "retryAfter": 0},
        }
        pace.received("router", {"error": "TimeoutError"}, 12, 2)
        pace.received("router", rejection.copy(), 13, 3)
        pace.received("router", {}, 15, 5)
        self.assertEqual((pace.failures, pace.successes, pace.interval), (1, 0, 2))
        self.assertEqual(pace.ready, 78)
        pace.dispatched(78)
        pace.received("router", rejection.copy(), 79, 1)
        self.assertEqual((pace.failures, pace.interval), (2, 4))
        self.assertEqual(pace.ready, 209)
