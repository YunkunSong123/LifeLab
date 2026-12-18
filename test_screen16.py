"""Offline checks for billing, identity, scoring, and restart regressions."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from town import bank15, bank16, routes16, screen16


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.plan, self.digest = screen16.checked()
        self.routes = self.plan["models"]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def execute(self, routes, send):
        return screen16.execute(self.folder, self.plan, self.digest, routes, send)

    def test_isolated_bank_and_balanced_pairs(self):
        old = {c["question"] for c in bank15.bank()}
        cases = bank16.bank()
        self.assertFalse(old.intersection(c["question"] for c in cases))
        self.assertEqual(len({c["question"] for c in cases}), 180)
        for a, b in zip(cases[::2], cases[1::2], strict=True):
            self.assertEqual(len(set(a["options"])), 4)
            if a["answer"]:
                self.assertNotEqual(a["answer"], b["answer"])
                self.assertEqual(a["options"], b["options"])
            else:
                self.assertEqual(a["options"], b["options"][::-1])
        for route in self.routes:
            body = routes16.payload(route, bank16.jobs()[0]["messages"])
            self.assertNotIn("answer", json.dumps(body))
            if route["service"] == "OpenRouter":
                self.assertFalse(body["provider"]["allow_fallbacks"])
                self.assertEqual(body["provider"]["only"], [route["provider"]])

    def test_wrong_provider_and_reasoning_redaction(self):
        route = self.routes[2]
        body = {"model": route["model"], "provider": "Other"}
        with self.assertRaises(ValueError):
            routes16.normalize(route, body)
        body.update(
            provider="CoreWeave",
            usage={"prompt_tokens": 77, "completion_tokens": 60},
            choices=[{"message": {"reasoning": "private", "content": '{"pick":"B"}'}}],
        )
        result = routes16.normalize(route, body)
        self.assertTrue(result["thinking_observed"])
        self.assertNotIn("private", json.dumps(result))
        body["model"] = "unexpected"
        with self.assertRaises(ValueError):
            routes16.normalize(route, body)

    def test_budget_and_free_pricing(self):
        send = Mock()
        with (
            patch.object(screen16, "BUDGET", 0.000001),
            self.assertRaisesRegex(ValueError, "费用保护线"),
        ):
            self.execute(self.routes[2:], send)
        send.assert_not_called()
        with self.assertRaisesRegex(ValueError, "免费端点"):
            screen16.audit_call(
                self.routes[0],
                {
                    "model": self.routes[0]["model"],
                    "provider": "SiliconFlow",
                    "cost": 0.2,
                },
            )

    def test_never_resend_unsettled_request(self):
        with self.assertRaises(InterruptedError):
            self.execute(self.routes, Mock(side_effect=InterruptedError))
        with self.assertRaisesRegex(ValueError, "未结算"):
            self.execute(self.routes, Mock(side_effect=AssertionError))

    def test_interrupted_rate_limit_and_incomplete_gate(self):
        with self.assertRaisesRegex(ValueError, "限流"):
            self.execute(self.routes, Mock(return_value={"error": "HTTP 429"}))
        data = screen16.report(self.folder, self.plan, self.digest)
        self.assertNotIn("scores", data["models"][0])
        self.assertFalse(data["all_eligible"])
        with self.assertRaisesRegex(ValueError, "限流"):
            self.execute(self.routes, Mock(return_value={"error": "HTTP 429"}))
        data = screen16.report(self.folder, self.plan, self.digest)
        self.assertEqual(data["models"][0]["completed"], 1)

    def test_perfect_fixture_and_unrepaired_alias(self):
        # Only the test fixture has the key. Never call a model in this test.
        answers = {c["id"]: c["answer"] or "A" for c in bank16.bank()}
        fixtures = {}
        for job in bank16.jobs():
            key = screen16.fingerprint(job["messages"])
            fixtures[key] = (
                json.dumps({"pick": answers[job["case"]]})
                if job["kind"] != "profile"
                else "{}"
            )
        seen = set()

        def send(route, messages):
            raw = fixtures[screen16.fingerprint(messages)]
            if (
                route == self.routes[0]
                and "居民" in messages[0]["content"]
                and not seen
            ):
                seen.add(1)
                raw = '{"answer":"A"}'
            return {
                "model": route["model"],
                "provider": routes16.PROVIDERS.get(
                    route.get("provider"), "SiliconFlow"
                ),
                "raw": raw,
                "input": 200,
                "output": 35,
                "thinking_observed": route["thinking"],
            }

        self.execute(self.routes[:2], send)
        partial = screen16.report(self.folder, self.plan, self.digest)
        self.assertFalse(partial["all_eligible"])
        self.assertEqual(partial["models"][0]["aliases"], 1)
        self.assertEqual(partial["models"][0]["scores"][0]["首答合法"], 199)
        screen16.execute(
            self.folder, self.plan, self.digest, self.routes, send, workers=16
        )
        full = screen16.report(self.folder, self.plan, self.digest)
        self.assertTrue(full["all_eligible"])
        self.assertEqual(sum(r["attempts"] for r in full["models"]), 2301)
        self.assertEqual(full["models"][-1]["scores"][0]["首答合法"], 200)
