"""Exercise the real admission checks with local fake replies. Never use credentials."""

import io
import tempfile
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from email.message import Message
from pathlib import Path
from threading import Event
from unittest.mock import patch

from town import admit21, launch21, launch27, meter21, routes16, watch27
from town.v49c import limits, transport
from town.v49c.limits import QWEN

KEY = "210801/324/52/work/1"
PROMPT = [{"role": "system", "content": "test"}, {"role": "user", "content": "test"}]


class Clock:
    now = 10000.0

    def advance(self, timeout):
        self.now += timeout

    def time(self):
        return self.now

    monotonic = time


class Scheduling(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.journal = meter21.Journal(self.folder / "study.sqlite", {})
        self.db = self.journal.db
        self.addCleanup(self.db.close)
        self.plan = admit21.plan21()
        self.enterContext(patch.object(watch27, "log"))

    def test_rate_metadata_from_http_error_excludes_private_content(self):
        class FakeHandler(urllib.request.BaseHandler):
            handler_order = 100

            def https_open(self, request):
                headers = Message()
                headers["Retry-After"] = "80"
                body = b'{"message":"private text. Details:TPM limit reached.","code":42}'
                return urllib.error.HTTPError(
                    request.full_url, 429, "test", headers, io.BytesIO(body)
                )

        details = {}
        token = limits.DETAILS.set(details)
        self.addCleanup(limits.DETAILS.reset, token)
        opener = urllib.request.build_opener(FakeHandler(), limits.ObserveLimits())
        route = next(r for r in self.plan["models"] if r["model"] == QWEN)
        with patch.object(urllib.request, "build_opener", return_value=opener):
            call = routes16.submit(route, routes16.payload(route, PROMPT), "local-test")
        self.assertEqual(call, {"error": "HTTP 429", "halt": False})
        self.assertEqual(details, {"dimension": "TPM", "retryAfter": 80, "code": 42})

    def test_identical_request_backoff_and_cache_hit_without_network(self):
        clock = Clock()
        self.enterContext(patch.object(transport, "time", clock))
        self.enterContext(patch.object(limits, "time", clock))
        dispatches = []

        def send(route, body):
            dispatches.append(clock.now)
            if len(dispatches) <= 4:
                limits.DETAILS.get()["retryAfter"] = 90
                return {"error": "HTTP 429", "halt": False}
            return launch21.simulated(route, body)

        meter = transport.PacedMeter(self.journal, self.plan, 10, send)
        with patch.object(meter.changed, "wait", clock.advance):
            self.assertEqual(meter(KEY, QWEN, PROMPT), "{}")
        self.assertEqual(dispatches, [10000, 10090, 10220, 10480, 10780])
        self.assertFalse(meter.stop.is_set())
        self.assertEqual(
            self.db.execute("SELECT count(*),count(distinct digest) FROM calls").fetchone(), (5, 1)
        )
        restart = transport.PacedMeter(self.journal, self.plan, 10, send)
        self.assertEqual(restart(KEY, QWEN, PROMPT), "{}")
        self.assertEqual(len(dispatches), 5)
        self.assertEqual(restart.spent, meter.spent)
        with self.assertRaisesRegex(ValueError, "请求变更"):
            restart(KEY, QWEN, [PROMPT[0], {"role": "user", "content": "changed"}])

    def test_queue_preserves_order_and_other_models_can_finish_while_qwen_waits(self):
        routes = [QWEN] * 20 + [launch27.GLM]
        tasks = [{"id": i} for i in range(len(routes))]
        gate = Event()
        meter = transport.PacedMeter(self.journal, self.plan, 10, launch21.simulated)
        events = []

        def resolve(person):
            if person["id"] == 0:
                self.assertTrue(gate.wait(3))
            events.append(person["id"])
            if person["id"] == 20:
                gate.set()
            return person["id"]

        with ThreadPoolExecutor(2) as pool:
            result = transport.ModelQueues(pool, routes, meter).map(resolve, tasks)
        self.assertEqual(events, [20, *range(20)])
        self.assertEqual(result, list(range(21)))

    def test_already_waiting_request_observes_new_rate_limit(self):
        clock = Clock()
        self.enterContext(patch.object(transport, "time", clock))
        self.enterContext(patch.object(limits, "time", clock))
        starts = []

        def send(route, body):
            starts.append(clock.now)
            return launch21.simulated(route, body)

        meter = transport.PacedMeter(self.journal, self.plan, 10, send)
        pace = meter.paces[launch27.GLM]
        pace.dispatched(clock.now)

        def wake(timeout):
            if clock.now == 10000:
                clock.advance(0.1)
                blocked = {"error": "HTTP 429", "limit49c": {"retryAfter": 80, "dimension": "RPM"}}
                pace.received(launch27.GLM, blocked, clock.now, 0.1)
            else:
                clock.advance(timeout)

        with patch.object(meter.changed, "wait", wake):
            meter(KEY, launch27.GLM, PROMPT)
        self.assertEqual(starts, [10080.1])

    def test_restart_respects_cooldown_and_pause_without_a_new_reservation(self):
        def pause_on_error(route, body):
            (self.folder / "PAUSE").touch()
            return {"error": "HTTP 429", "halt": False}

        meter = transport.PacedMeter(self.journal, self.plan, 10, pause_on_error)
        with self.assertRaisesRegex(ValueError, "暂停"):
            meter(KEY, QWEN, PROMPT)
        restart = transport.PacedMeter(self.journal, self.plan, 10, launch21.simulated)
        self.assertGreater(restart.paces[QWEN].ready - transport.time.monotonic(), 60)
        self.assertEqual(
            self.db.execute("SELECT count(*),count(reply) FROM calls").fetchone(), (1, 1)
        )
        self.assertEqual(restart.spent, 0)

    def test_late_success_does_not_cancel_rate_limit_and_sustained_success_speeds_up(self):
        pace = limits.Pace.for_model(launch27.GLM)
        pace.dispatched(10)
        pace.dispatched(11)
        pace.received(
            launch27.GLM,
            {"error": "HTTP 429", "limit49c": {"dimension": "RPM", "retryAfter": 120}},
            12,
            1,
        )
        pace.received(launch27.GLM, {}, 13, 3)
        self.assertEqual(pace.ready, 132)
        self.assertTrue(pace.recovering)
        self.assertEqual(pace.successes, 0)
        old = pace.interval
        for _ in range(6):
            start = pace.ready
            pace.dispatched(start)
            pace.received(launch27.GLM, {}, start + 0.5, 0.5)
        self.assertFalse(pace.recovering)
        self.assertLess(pace.interval, old)

    def test_unconfirmed_submission_and_budget_remain_hard_stops(self):
        def uncertain(route, body):
            raise RuntimeError("interrupted")

        meter = transport.PacedMeter(self.journal, self.plan, 1e-9, uncertain)
        with self.assertRaisesRegex(ValueError, "预算"):
            meter(KEY, routes16.GRANITE, PROMPT)
        self.assertEqual(self.db.execute("SELECT count(*) FROM calls").fetchone()[0], 0)
        meter = transport.PacedMeter(self.journal, self.plan, 10, uncertain)
        with self.assertRaisesRegex(ValueError, "意外中断"):
            meter(KEY, QWEN, PROMPT)
        with self.assertRaisesRegex(ValueError, "回执未知"):
            meter21.Journal(self.folder / "study.sqlite", {})

    def test_token_spacing_and_bad_credentials(self):
        pace = limits.Pace.for_model(QWEN)
        pace.dispatched(5)
        pace.received(QWEN, {"input": 3900, "output": 100}, 6, 1)
        self.assertEqual(pace.ready, 9)
        meter = transport.PacedMeter(
            self.journal, self.plan, 10, lambda *_: {"error": "HTTP 401", "halt": True}
        )
        with self.assertRaisesRegex(ValueError, "HTTP 401"):
            meter(KEY, QWEN, PROMPT)
        self.assertTrue(meter.stop.is_set())
        self.assertEqual(self.db.execute("SELECT count(*) FROM calls").fetchone()[0], 1)
