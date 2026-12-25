"""Offline regression for a sender answering with role descriptions instead of codes."""

import json
import unittest
from copy import deepcopy

from test_scope34 import social_view
from town import limited34, policy, scope34


class IntentReselection(unittest.TestCase):
    def setUp(self):
        self.view = social_view()
        self.text = "请和我一起合办果酱教学，双方各出1币。"
        self.draft = policy.encode(
            {"pick": "206", "to": "梁晴#7", "message": self.text}
        )
        role = '{"intent":"发起人"}'
        description = '{"intent":"发起人，想和对方合办果酱课"}'
        self.invalid = [role, role] + [description] * 5 + [role]
        self.sent = []

    def authorize(self, replies):
        def send(field, number, messages):
            self.sent.append((field, number, messages))
            return replies[len(self.sent) - 1]

        return scope34.authorize(
            self.view, "social", self.draft, send, protocol=limited34
        )

    def test_reselection_keeps_order_and_requires_separate_consent(self):
        replies = [*self.invalid, '{"intent":"果酱"}', '{"decision":"确认"}']
        final, record = self.authorize(replies)
        self.assertEqual(final, self.draft)
        self.assertEqual(record["draft"], self.draft)
        self.assertEqual(
            [(field, n) for field, n, _ in self.sent],
            [("intent", n) for n in range(1, 10)] + [("social", 1)],
        )
        prompts = [messages for _, _, messages in self.sent]
        for i, messages in enumerate(prompts[:8]):
            self.assertEqual(messages, limited34.request(self.text, False, i > 0))
        original = prompts[0][1]["content"]
        retry = prompts[8][1]["content"]
        self.assertNotEqual(retry, original)
        self.assertIn(self.text, retry)
        self.assertNotIn("梁晴#7", retry)
        codes = [policy.encode({"intent": role}) for role in limited34.OPTIONS]
        self.assertEqual(
            sorted(codes, key=original.index), sorted(codes, key=retry.index)
        )
        self.assertIn("梁晴#7", prompts[9][1]["content"])
        self.assertEqual(
            [step["raw"] for step in record["scope34"]["attempts"]], replies[:9]
        )
        self.assertEqual(
            scope34.replay(self.view, "social", self.draft, record, protocol=limited34),
            (final, prompts),
        )
        bad = deepcopy(record)
        bad["scope34"]["attempts"][8]["prompt"] = "伪造"
        with self.assertRaises(ValueError):
            scope34.replay(self.view, "social", self.draft, bad, protocol=limited34)

    def test_mismatched_role_cancels_without_switching_project(self):
        final, record = self.authorize([*self.invalid, '{"intent":"短片"}'])
        self.assertEqual(json.loads(final), {"pick": "201"})
        self.assertEqual(record["checks"][0]["decision"], scope34.DECLINED)
        self.assertEqual(record["checks"][0]["attempts"], [])

    def test_exhaustion_never_supplies_intent_or_consent(self):
        with self.assertRaisesRegex(ValueError, "未取得明确本意"):
            self.authorize(self.invalid + self.invalid[:4])
        self.assertEqual(
            [(field, n) for field, n, _ in self.sent],
            [("intent", n) for n in range(1, 13)],
        )

    def test_additional_attempts_do_not_extend_consent(self):
        replies = [*self.invalid, '{"intent":"果酱"}'] + ['{"decision":"是"}'] * 8
        with self.assertRaisesRegex(ValueError, "交易确认连续无效"):
            self.authorize(replies)
        self.assertEqual(
            [(field, n) for field, n, _ in self.sent[9:]],
            [("social", n) for n in range(1, 9)],
        )
