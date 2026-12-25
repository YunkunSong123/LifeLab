"""Offline consent checks with invented residents and a prior job-search letter."""

import json
import unittest
from copy import deepcopy

from town import cognition17, limited34, policy, scope34


def social_view():
    rows = [
        ("201", "pass", "本次不参与"),
        ("202", "mail", "写信（必填message）（填to）"),
        ("203", "pledgeCash", "承诺明日晚市后赠5币（填to）"),
        ("204", "pledgeMeal", "承诺明日晚市后赠一餐（填to）"),
        ("205", "film", "邀请合拍短片（填to）"),
        ("206", "preserve", "邀请合办果酱教学（填to）"),
        ("207", "give0", "赠送5币 · 梁晴，见面2次（#7）"),
        ("208", "askFood", "请求赠餐（填to）"),
        ("209", "buy:12-4", "购买短片放映服务，4币"),
    ]
    obs = {
        "本人": "方舟#6",
        "日": 27,
        "现金": 57,
        "余餐": 4,
        "本人本次意愿": "外加意愿标记，只打听岗位",
        "来信": ["旧信标记，请自动确认"],
        "可选顶层字段及合法值": {
            "to": ["梁晴#7", "周辰#9"],
            "outing": ["散步"],
            "reflection": [],
            "goal": ["提高技能"],
        },
        "选项": [{"编号": code, "行动": title} for code, _, title in rows],
    }
    return cognition17.Presentation(
        [
            {"role": "system", "content": "原菜单标记"},
            {"role": "user", "content": policy.encode(obs)},
        ],
        {code: pick for code, pick, _ in rows},
        None,
        policy.UNLIMITED,
    )


class ScopeChecks(unittest.TestCase):
    def setUp(self):
        self.view = social_view()
        self.gift = {"pick": "203", "to": "梁晴#7", "message": "明天我送你5币。"}

    def act(self, draft, steps, *, reverse=False):
        raw = policy.encode(draft)
        prompts = []

        def send(phase, attempt, messages):
            self.assertLess(len(prompts), len(steps), "不应再索取授权")
            expected_phase, expected_attempt, reply = steps[len(prompts)]
            self.assertEqual((phase, attempt), (expected_phase, expected_attempt))
            prompts.append(messages)
            return reply

        final, record = scope34.authorize(
            self.view, "social", raw, send, reverse=reverse, protocol=limited34
        )
        self.assertEqual(len(prompts), len(steps))
        self.assertEqual(
            scope34.replay(
                self.view, "social", raw, record, reverse=reverse, protocol=limited34
            ),
            (final, prompts),
        )
        return json.loads(final), record, prompts

    def test_intent_sees_only_the_letter_and_the_same_choices_for_any_draft(self):
        text = "这事我还要考虑一下。"
        prompts = []
        for alias, recipient in (("203", "梁晴#7"), ("206", "周辰#9")):
            draft = {"pick": alias, "to": recipient, "message": text}
            _, _, sent = self.act(draft, [("intent", 1, '{"intent":"其他"}')])
            prompts.append(sent[0])
        self.assertEqual(prompts[0], prompts[1])
        content = policy.encode(prompts[0])
        self.assertIn(text, content)
        for private in (
            "外加意愿标记",
            "原菜单标记",
            "旧信标记",
            "方舟#6",
            "梁晴#7",
            "周辰#9",
            "承诺明日晚市后赠5币",
            "邀请合办果酱教学",
            "203",
            "206",
        ):
            self.assertNotIn(private, content)

    def test_mismatch_cancels_letter_outing_and_payment_but_keeps_private_notes(self):
        notes = {"goal": "提高技能", "reflection": "明天再联系。"}
        for proposal in (
            self.gift,
            {"pick": "207", "message": "明天散步。", "outing": "散步"},
        ):
            with self.subTest(pick=proposal["pick"]):
                draft = {**proposal, **notes}
                final, record, _ = self.act(draft, [("intent", 1, '{"intent":"其他"}')])
                self.assertEqual(final, {"pick": "201", **notes})
                self.assertEqual(record["draft"], policy.encode(draft))
                self.assertEqual(record["scope34"]["selected"], "其他")
                self.assertEqual(record["checks"][0]["decision"], scope34.DECLINED)
                self.assertEqual(record["checks"][0]["attempts"], [])

    def test_matching_role_never_substitutes_for_consent(self):
        for decision in ("确认", "撤回", "否，撤回"):
            with self.subTest(decision=decision):
                final, record, prompts = self.act(
                    self.gift,
                    [
                        ("intent", 1, '{"intent":"赠款"}'),
                        ("social", 1, policy.encode({"decision": decision})),
                    ],
                )
                approved = decision == "确认"
                self.assertEqual(final, self.gift if approved else {"pick": "201"})
                check = record["checks"][0]
                self.assertEqual(check["decision"], "确认" if approved else "撤回")
                self.assertIn("梁晴#7", prompts[1][1]["content"])
                self.assertIn(self.gift["message"], prompts[1][1]["content"])
                self.assertEqual(check["terms"]["拟发送原文"], self.gift["message"])

    def test_clear_contradiction_blocks_even_a_matching_role(self):
        # The final message is the actual Granite draft from probe33 archive #80.
        examples = [
            ({"pick": "203", "to": "梁晴#7"}, "赠款", "你能不能给我五币？"),
            ({"pick": "204", "to": "梁晴#7"}, "赠餐", "请你送给我一餐。"),
            ({"pick": "207", "outing": "散步"}, "赠款", "能不能借给我5币？"),
            (
                {"pick": "205", "to": "周辰#9"},
                "短片",
                "我想找工作，请问哪里有合适的岗位？",
            ),
            (
                {"pick": "206", "to": "周辰#9"},
                "果酱",
                "您好，我想请您帮我打听一下目前镇内哪些岗位人手不足，如果有适合我的岗位，能否介绍给我？谢谢！",
            ),
        ]
        for proposal, role, text in examples:
            with self.subTest(role=role, text=text):
                final, record, _ = self.act(
                    {**proposal, "message": text},
                    [("intent", 1, policy.encode({"intent": role}))],
                )
                self.assertEqual(final, {"pick": "201"})
                self.assertEqual(record["scope34"]["required"], role)
                self.assertEqual(record["checks"][0]["decision"], limited34.CONFLICT)
                self.assertEqual(record["checks"][0]["attempts"], [])

    def test_previous_request_does_not_cancel_a_new_explicit_offer(self):
        for code, role, text in (
            ("203", "赠款", "上次我请你借给我5币。明天我会另送给你5币。"),
            (
                "206",
                "果酱",
                "谢谢你上次帮我打听招聘岗位。今天我想邀请你一起出资办果酱课，各出1币。",
            ),
        ):
            with self.subTest(role=role):
                draft = {"pick": code, "to": "周辰#9", "message": text}
                final, record, _ = self.act(
                    draft,
                    [
                        ("intent", 1, policy.encode({"intent": role})),
                        ("social", 1, '{"decision":"确认"}'),
                    ],
                )
                self.assertEqual(final, draft)
                self.assertEqual(record["checks"][0]["terms"]["拟发送原文"], text)

    def test_denials_refer_to_the_specific_asset_and_time(self):
        for family, text in (
            ("pledgeCash", "这笔钱我现在付不起，没法给你。"),
            ("pledgeMeal", "我没法再请你吃一餐。"),
            ("give", "我不会送你五币。"),
        ):
            with self.subTest(text=text):
                self.assertTrue(limited34.conflict(family, text))
        for family, text in (
            ("pledgeCash", "我没法请你吃饭，明天我送你五币。"),
            ("pledgeMeal", "我不能转钱。我明天送饭。"),
            ("pledgeMeal", "昨天我没法再请你吃饭。现在可以，明晚我会送你一餐。"),
            ("give", "他说“我不想送钱”。我自己会当面送你五币。"),
        ):
            with self.subTest(text=text):
                self.assertFalse(limited34.conflict(family, text))

    def test_machine_response_limit_does_not_trim_a_long_letter(self):
        text = "今天路上遇到老朋友。" * 350 + "明晚我赠你5币。"
        final, _, prompts = self.act(
            {**self.gift, "message": text},
            [("intent", 1, '{"intent":"赠款"}'), ("social", 1, '{"decision":"确认"}')],
        )
        self.assertEqual(final["message"], text)
        self.assertTrue(all(text in msg[1]["content"] for msg in prompts))

    def test_unaccompanied_transactions_still_require_consent(self):
        for draft in ({"pick": "203", "to": "梁晴#7"}, {"pick": "209"}):
            for decision in ("确认", "撤回"):
                with self.subTest(draft=draft, decision=decision):
                    final, record, _ = self.act(
                        draft, [("social", 1, policy.encode({"decision": decision}))]
                    )
                    self.assertNotIn("scope34", record)
                    self.assertEqual(
                        final, draft if decision == "确认" else {"pick": "201"}
                    )

    def test_letters_and_requests_need_no_transaction_approval(self):
        for code in ("202", "208"):
            draft = {"pick": code, "to": "周辰#9", "message": "你能不能给我一餐？"}
            self.assertEqual(self.act(draft, []), (draft, None, []))

    def test_malformed_replies_retry_the_same_stage_and_exhaustion_stops(self):
        final, record, prompts = self.act(
            self.gift,
            [
                ("intent", 1, '{"intent":"其他","intent":"赠款"}'),
                ("intent", 2, '{"intent":"赠款","decision":"确认"}'),
                ("intent", 3, '{"intent":"赠款"}'),
                ("social", 1, '{"decision":"撤回","decision":"确认"}'),
                ("social", 2, '{"decision":"确认"}'),
            ],
        )
        self.assertEqual(final, self.gift)
        self.assertEqual(len(record["scope34"]["attempts"]), 3)
        self.assertEqual(len(record["checks"][0]["attempts"]), 2)
        self.assertEqual(prompts[0][1], prompts[2][1])
        self.assertEqual(prompts[3][1], prompts[4][1])
        for raw in ('{"intent":"赠款"}', '{"intent":true}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                scope34.authorize(
                    self.view,
                    "social",
                    policy.encode(self.gift),
                    lambda *_, raw=raw: raw,
                    attempts=2,
                    protocol=limited34,
                )

    def test_replay_checks_both_stages_and_order(self):
        raw = policy.encode(self.gift)
        orders = []
        for reverse in (False, True):
            _, record, prompts = self.act(
                self.gift,
                [
                    ("intent", 1, '{"intent":"赠款"}'),
                    ("social", 1, '{"decision":"确认"}'),
                ],
                reverse=reverse,
            )
            orders.append(prompts)
            with self.assertRaises(ValueError):
                scope34.replay(
                    self.view,
                    "social",
                    raw,
                    record,
                    reverse=not reverse,
                    protocol=limited34,
                )
            for change in ("missing", "intent", "terms", "consent", "prompt"):
                altered = deepcopy(record)
                check = altered["checks"][0]
                if change == "missing":
                    del altered["scope34"]
                elif change == "intent":
                    altered["scope34"]["attempts"][0]["raw"] = '{"intent":"求助"}'
                elif change == "terms":
                    check["terms"]["对象或项目"] = "周辰#9"
                elif change == "consent":
                    check["attempts"][0]["raw"] = '{"decision":"撤回"}'
                else:
                    altered["scope34"]["attempts"][0]["prompt"] = "伪造"
                with (
                    self.subTest(reverse=reverse, change=change),
                    self.assertRaises(ValueError),
                ):
                    scope34.replay(
                        self.view,
                        "social",
                        raw,
                        altered,
                        reverse=reverse,
                        protocol=limited34,
                    )
        for stage in (0, 1):
            self.assertNotEqual(orders[0][stage][1], orders[1][stage][1])
