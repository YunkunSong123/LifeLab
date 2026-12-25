"""The two routes must stay distinct even in the same world and day."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from town import admit21, routes16, screen16
from town.v49c.limits import QWEN
from town.v49c.transport import PacedMeter
from town.v49e import feather, probe, study


class Featherless(unittest.TestCase):
    def setUp(self):
        self.old = next(r for r in admit21.plan21()["models"] if r["model"] == QWEN)
        self.new = feather.route_for(self.old)

    def test_route_stays_fixed_within_open_windows(self):
        boundary = {
            "closedDays": {"210801": 323, "210802": 0},
            "legacyWindows": ["210801/324/7/social"],
        }
        messages = probe.messages(0)
        before = routes16.payload(self.old, messages)
        with study.routing(boundary):
            for base in (self.old, self.new):
                meter = object.__new__(PacedMeter)
                meter.routes = {QWEN: base}
                for key in ("210801/323/7/work/1", "210801/324/7/social/reply/2"):
                    route = PacedMeter.route_for(meter, key, QWEN, messages)
                    self.assertEqual(before, routes16.payload(route, messages))
                for key in (
                    "210801/324/8/social/action/1",
                    "210801/324/7/market/1",
                    "210802/1/1/work/1",
                ):
                    route = PacedMeter.route_for(meter, key, QWEN, messages)
                    self.assertEqual(route, self.new)
                    body = routes16.payload(route, messages)
                    self.assertEqual(
                        body.pop("chat_template_kwargs"), {"enable_thinking": False}
                    )
                    self.assertEqual(dict(body, enable_thinking=False), before)
            self.assertNotIn(feather.SERVICE, routes16.SERVICES)
            admit21.plan21()
        self.assertNotIn(feather.PROVIDER, routes16.PROVIDERS)

    def test_plan_rejects_chat_and_empty_balance(self):
        for identifier, credit in (
            ("feather_pro_plus", "5"),
            ("feather_request_pricing", "0"),
        ):
            with (
                patch.object(
                    feather,
                    "metadata",
                    return_value={
                        "id": identifier,
                        "credits": credit,
                        "api_access": True,
                    },
                ),
                self.assertRaises(ValueError),
            ):
                feather.account("local-test")

    def test_direct_response_cost_and_no_hidden_thinking(self):
        answer = {
            "model": QWEN,
            "choices": [{"finish_reason": "stop", "message": {"content": "{}"}}],
            "usage": {"prompt_tokens": 250, "completion_tokens": 3, "cost": 0.00003},
        }
        with feather.protocol():
            record = routes16.normalize(self.new, answer)
            screen16.audit_call(self.new, record)
            self.assertEqual(record["provider"], feather.SERVICE)
            answer["choices"][0]["message"]["reasoning_content"] = "hidden"
            with self.assertRaisesRegex(ValueError, "推理"):
                screen16.audit_call(self.new, routes16.normalize(self.new, answer))
            for cost in (None, 1.0):
                answer["usage"]["cost"] = cost
                with self.assertRaises(ValueError):
                    routes16.normalize(self.new, answer)

    def test_probe_is_bounded_replayable_and_never_reuses_a_key(self):
        def reply(route, body):
            digit = next(replies)
            return {
                "provider": feather.SERVICE,
                "model": QWEN,
                "raw": '{"pick":"' + digit + '"}',
                "finish": "stop",
                "input": 100,
                "output": 10,
                "cost": 0.00001625,
            }

        replies = iter(["275", "582", "hello"])
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            result = probe.exercise(folder, reply)
            self.assertEqual(result["passed"], 3)
            self.assertTrue(0 < result["feeCNY"] <= probe.CAP)
            self.assertEqual(probe.exercise(folder, reply), result)
        with (
            patch.object(
                routes16, "credentials", lambda services: {s: "same" for s in services}
            ),
            self.assertRaises(ValueError),
        ):
            feather.key()

    def test_json_mode_ignored(self):
        with self.assertRaisesRegex(ValueError, "JSON"):
            probe.verify_call(
                {
                    "raw": "hello",
                    "cost": 0.0001,
                    "input": 10,
                    "output": 1,
                    "finish": "stop",
                },
                None,
            )
