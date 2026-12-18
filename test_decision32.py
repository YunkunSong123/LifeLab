"""Only actual menu labels may be normalized. Keep the complete original replies."""

import json
import unittest

from social_fixture import social_case
from town import choice31, label32, neutral32, policy, probe31


class DecisionChecks(unittest.TestCase):
    def test_brackets_preserve_identity_and_duplicate_keys_stay_invalid(self):
        menu = {"titles": {"meet": "见面"}}
        self.assertEqual(
            label32.normalize(menu, '{"action":"【见面】"}'), '{"action":"见面"}'
        )
        for text in ("【见面】请确认", "见面】", "【见面", "【会面】", "【 见面 】"):
            raw = policy.encode({"action": text})
            self.assertEqual(label32.normalize(menu, raw), raw)
        with self.assertRaises(ValueError):
            label32.normalize(menu, '{"action":"见面","action":"【见面】"}')

    def test_typed_recipient_and_commitment_integrity(self):
        case = social_case()
        view = probe31.prepare_view(case, "plain", "normal")
        recipient = case["recipient"]
        first = policy.encode({"action": "【承诺赠5币】"})
        responses = iter(
            [
                first,
                *[
                    policy.encode({"to": recipient, "message": body})
                    for body in (
                        "叶清和#28，您好。",
                        "我不打算给你5币。",
                        "我会给夏远山一餐。",
                        "他会给你一餐。我明天给你5币。",
                    )
                ],
            ]
        )
        raw, trace = choice31.decide(
            view,
            lambda *_: next(responses),
            attempts=4,
            plain=True,
            checked=True,
            display=neutral32,
        )
        self.assertEqual(trace[0]["raw"], first)
        self.assertEqual([x["phase"] for x in trace], ["action"] + ["target"] * 4)
        self.assertEqual(sum("error" in x for x in trace), 3)
        self.assertEqual(
            json.loads(view.decode(raw)),
            {
                "pick": "pledgeCash",
                "to": recipient,
                "message": "他会给你一餐。我明天给你5币。",
            },
        )

    def test_no_mail_placeholder_in_the_model_prompt(self):
        case = social_case()
        menu = choice31.build(case["messages"], case["mapping"])
        text = neutral32.target_prompt(menu, "mail")[1]["content"]
        self.assertNotIn("写给收件人的信", text)
        self.assertIn("message", text)
        self.assertNotIn(
            "保留已有关系与承诺", neutral32.action_prompt(menu)[1]["content"]
        )
