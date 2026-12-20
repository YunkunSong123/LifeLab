"""Regression tests for a wave of rate-limited Featherless requests."""

import unittest
from unittest.mock import patch

from offline_fixtures import dispatch_spec
from town import meter21, routes16, screen16
from town.v49c.limits import QWEN
from town.v49i import concurrency


class AdaptiveDispatch(unittest.TestCase):
    def test_simultaneous_rejections_share_backoff_then_recover(self):
        pace = concurrency.AdaptivePace.for_model(QWEN)
        pace.capacity = 20
        for _ in range(20):
            pace.dispatched(10)
        for i in range(8):
            error = {
                "error": "HTTP 429",
                "limit49c": {"dimension": "unknown", "retryAfter": 2},
            }
            pace.received(QWEN, error, 12 + i * 0.01, 2)
        self.assertEqual(pace.capacity, 12)
        self.assertAlmostEqual(pace.blocked_until, 14.07)
        self.assertEqual(pace.waves, 1)
        good = {"input": 3600, "output": 6}
        for _ in range(12):
            pace.received(QWEN, good.copy(), 17, 7)
        self.assertTrue(pace.recovering)
        for i in range(60):
            pace.dispatched(18 + i)
            pace.received(QWEN, good.copy(), 19 + i, 1)
        self.assertFalse(pace.recovering)
        self.assertEqual(pace.capacity, 13)
        self.assertEqual(pace.outstanding, 0)

    def test_capacity_wait_releases_on_success(self):
        pace = concurrency.AdaptivePace.for_model(QWEN)
        for _ in range(pace.capacity):
            pace.dispatched(10)
        self.assertGreater(pace.ready, 11)
        pace.received(QWEN, {"input": 30, "output": 8}, 12, 2)
        self.assertLessEqual(pace.ready, 12)

    def test_only_new_explicit_rejections_release_holds(self):
        spec = dispatch_spec()
        route = next(r for r in spec["models"] if r["model"] == QWEN)
        route = dict(route, input_reserve=routes16.SOCIAL_INPUT)
        rejection = {"error": "HTTP 429", "halt": False}
        with (
            patch.object(routes16, "submit", return_value=rejection.copy()),
            concurrency.protocol(),
        ):
            call = routes16.submit(route, {}, None)
            self.assertEqual(screen16.charge(route, call, 7.2, meter21.reserve), 0)
            self.assertGreater(
                screen16.charge(route, rejection, 7.2, meter21.reserve), 0
            )
            self.assertGreater(
                screen16.charge(route, {"error": "TimeoutError"}, 7.2, meter21.reserve),
                0,
            )
