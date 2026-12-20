"""Provider-default output length must not relax the formal decision or billing rules."""

import io
import json
import unittest
import urllib.request
from unittest.mock import patch

from town import admit21, meter21, policy, reply39, routes16, screen16
from town.v49c.limits import QWEN
from town.v49c.transport import PacedMeter
from town.v49e import feather, probe, study
from town.v49f import transport


class ProviderDefault(unittest.TestCase):
    def setUp(self):
        self.old = [
            feather.route_for(r) if r["model"] == QWEN else r
            for r in admit21.plan21()["models"]
        ]
        self.spec = {
            "models": [dict(r, max_tokens=None) for r in self.old],
            "continuation49f": {"firstDay": {"210801": 332, "210802": 1}},
        }
        self.meter = object.__new__(PacedMeter)
        self.meter.routes = {
            r["model"]: dict(r, input_reserve=routes16.SOCIAL_INPUT)
            for r in self.spec["models"]
        }
        self.messages = probe.messages(0)
        self.enterContext(
            study.routing(
                {"closedDays": {"210801": 323, "210802": 0}, "legacyWindows": []}
            )
        )
        self.enterContext(transport.protocol(self.spec))

    def test_cutover_includes_all_phases_and_retries(self):
        for old in self.old:
            expected = routes16.payload(old, self.messages)
            for phase in (
                "work/1",
                "market/confirm/2",
                "social/reply/1/net/2",
                "probe/满意度",
            ):
                for seed, day in ((210801, 331), (210801, 332), (210802, 1)):
                    key = f"{seed}/{day}/47/{phase}"
                    route = self.meter.route_for(key, old["model"], self.messages)
                    body = routes16.payload(route, self.messages)
                    if day == 331:
                        self.assertEqual(body, expected)
                    else:
                        self.assertNotIn("max_tokens", body)
                        self.assertNotIn("max_completion_tokens", body)
                        self.assertEqual(dict(body, max_tokens=256), expected)
                        self.assertGreaterEqual(
                            meter21.reserve(route, 7),
                            routes16.estimate(route, 7, 1000, 512),
                        )

    def test_http_omits_limits_and_keeps_route_audit(self):
        with feather.endpoint(), patch.object(urllib.request, "build_opener") as opener:
            for route in self.meter.routes.values():
                body = routes16.payload(route, self.messages)
                answer = {
                    "model": route["model"],
                    "provider": routes16.PROVIDERS.get(
                        route.get("provider"), "SiliconFlow"
                    ),
                    "choices": [
                        {"finish_reason": "stop", "message": {"content": "{}"}}
                    ],
                    "usage": {
                        "prompt_tokens": 100,
                        "completion_tokens": 512,
                        "cost": 0,
                    },
                }
                opener.return_value.open.return_value = io.BytesIO(
                    json.dumps(answer).encode()
                )
                result = routes16.submit(route, body, "offline")
                sent = json.loads(opener.return_value.open.call_args.args[0].data)
                self.assertEqual(body, sent)
                self.assertNotIn("max_tokens", sent)
                self.assertEqual(result["output49f"], "provider-default")
                screen16.audit_call(route, result)
                self.assertIsNone(
                    self.meter.result(route, dict(result, finish="length"))
                )
                with self.assertRaises(ValueError):
                    routes16.submit(
                        route, dict(body, max_completion_tokens=256), "offline"
                    )
                with self.assertRaises(ValueError):
                    routes16.submit(dict(route, thinking=True), body, "offline")
            self.assertEqual(opener.return_value.open.call_count, 5)

    def test_long_text_cannot_invent_new_invitation_ids(self):
        padding = " " * 17000
        valid = padding + '{"66":"暂缓"}'
        with transport.response_check(self.spec, 210801, 331):
            self.assertFalse(policy.valid_size(valid, None))
        with transport.response_check(self.spec, 210801, 332):
            self.assertTrue(policy.valid_size(valid, None))
            self.assertFalse(policy.valid_size(None, None))
            page = [{"编号": 66}]
            self.assertEqual(reply39.parse(page, valid), {66: "暂缓"})
            with self.assertRaises(ValueError):
                reply39.parse(page, padding + '{"66":"暂缓","67":{}}')
        self.assertFalse(policy.valid_size(valid, None))
