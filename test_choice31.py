"""Offline checks of the two-step social menu, with no model transport."""

import json
import unittest

from town import choice31, cognition17, policy, social30


class SocialChoices(unittest.TestCase):
    def setUp(self):
        rows = [
            ("100", "pass", "本次不参与"),
            ("101", "mail", "写信（必填message）（填to）"),
            ("102", "pledgeMeal", "承诺明日晚市后赠一餐（填to）"),
            ("103", "pledgeCash", "承诺明日晚市后赠5币（填to）"),
            ("104", "meet0", "见面 · 林晴，见面2次（#4）"),
            ("105", "meet1", "见面 · 林晴，见面1次（#7）"),
            ("106", "accept:12-4", "接受林晴#4的短片放映，各付1币"),
            ("107", "accept:13-4", "接受林晴#4的短片放映，各付1币"),
            ("108", "film", "邀请合拍短片（填to）"),
        ]
        self.targets = ["林晴#4", "林晴#7", "周雨#8"]
        obs = {
            "提示": social30.RULES,
            "本人": "陈安#1",
            "可选顶层字段及合法值": {
                "to": self.targets,
                "outing": ["观鸟", "散步"],
                "goal": ["买房"],
            },
            "选项": [{"编号": code, "行动": title} for code, _, title in rows],
        }
        self.view = cognition17.Presentation(
            [
                {"role": "system", "content": ""},
                {"role": "user", "content": policy.encode(obs)},
            ],
            {code: pick for code, pick, _ in rows},
            None,
            policy.UNLIMITED,
        )

    def choose(self, *replies, **kwargs):
        answers = iter(replies)
        self.sent = []

        def send(phase, attempt, messages):
            self.sent.append((phase, attempt, json.loads(messages[1]["content"])))
            reply = next(answers)
            return policy.encode(reply) if isinstance(reply, dict) else reply

        raw, self.trace = choice31.decide(self.view, send, **kwargs)
        return json.loads(raw) if raw is not None else None

    def test_reversing_each_stage_keeps_identity_and_choice(self):
        inputs = [
            {"action": "写信", "goal": "买房"},
            {"to": "林晴#7", "message": "周末聊园艺。"},
        ]
        chosen = self.choose(*inputs)
        self.assertEqual(chosen, {"pick": "101", "goal": "买房", **inputs[1]})
        first, second = [row[2] for row in self.sent]
        self.assertEqual(second["可选对象"], self.targets)
        self.assertNotIn("可选对象", first)
        self.assertEqual(sum(o["行动"] == "见面" for o in first["可选行动"]), 1)
        for actions, targets in [(True, False), (False, True)]:
            self.assertEqual(
                self.choose(*inputs, flip_actions=actions, flip_targets=targets), chosen
            )
            self.assertEqual(
                self.sent[0][2]["可选行动"],
                first["可选行动"][::-1] if actions else first["可选行动"],
            )
            self.assertEqual(
                self.sent[1][2]["可选对象"],
                self.targets[::-1] if targets else self.targets,
            )

    def test_invalid_action_does_not_enter_recipient_stage(self):
        for response in [
            None,
            '{"action":"写信","action":"承诺赠5币"}',
            {"action": "写信", "to": "林晴#4"},
            {"action": "不存在的行动"},
        ]:
            with self.subTest(response=response):
                self.assertIsNone(self.choose(response))
                self.assertEqual(len(self.sent), 1)
                self.assertIn("error", self.trace[0])

    def test_explicit_false_preserves_valid_target_and_message_only(self):
        invite = {"action": "邀请合拍短片"}
        target = {"to": "林晴#7", "message": "邀请你合拍短片"}
        self.assertEqual(
            self.choose(invite, {**target, "cancel": False}, checked=True),
            {"pick": "108", **target},
        )
        self.assertEqual(
            self.choose(invite, {"cancel": True}, checked=True), {"pick": "100"}
        )
        for invalid in [
            {"cancel": False},
            {"cancel": False, "to": "林晴#8"},
            {**target, "cancel": True},
            {**target, "cancel": 0},
            {**target, "cancel": None},
            {**target, "cancel": "false"},
            {**target, "cancel": False, "action": "写信"},
            '{"cancel":true,"cancel":false,"to":"林晴#7"}',
        ]:
            with self.subTest(invalid=invalid):
                self.assertIsNone(self.choose(invite, invalid, checked=True))

    def test_invalid_target_never_becomes_pass_or_a_default_recipient(self):
        for response in [
            '{"to":"林晴#4","to":"林晴#7"}',
            {"to": "林晴#8"},
            {"to": "陈安#1"},
            {"to": "林晴"},
            {"to": "林晴#4", "action": "写信"},
            {"cancel": True, "to": "林晴#7"},
            {"to": "林晴#4", "message": "明天我送你一餐。"},
        ]:
            with self.subTest(response=response):
                self.assertIsNone(self.choose({"action": "承诺赠5币"}, response))
                self.assertIn("error", self.trace[-1])
        self.assertIsNone(
            self.choose(
                {"action": "承诺赠一餐"}, {"to": "林晴#4", "message": "我会给你5币。"}
            )
        )
        self.assertIsNone(
            self.choose({"action": "写信"}, {"to": "林晴#4", "message": "  "})
        )

    def test_target_retry_keeps_the_original_action_and_logs_both_replies(self):
        result = self.choose(
            {"action": "承诺赠5币"}, {"to": "周雨#7"}, {"to": "周雨#8"}, attempts=2
        )
        self.assertEqual(result, {"pick": "103", "to": "周雨#8"})
        self.assertEqual(
            [(step, n) for step, n, _ in self.sent],
            [("action", 1), ("target", 1), ("target", 2)],
        )
        self.assertEqual(self.sent[1][2], self.sent[2][2])
        self.assertIn("error", self.trace[1])
        self.assertNotIn("error", self.trace[2])
        self.assertNotEqual(self.trace[1]["prompt"], self.trace[2]["prompt"])

    def test_explicit_cancel_and_opt_out(self):
        self.assertEqual(
            self.choose({"action": "邀请合拍短片"}, {"cancel": True}), {"pick": "100"}
        )
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(self.choose({"action": "本次不参与"}), {"pick": "100"})
        self.assertEqual(len(self.sent), 1)

    def test_existing_meeting_target_and_direct_invite_are_distinct(self):
        self.assertIsNone(self.choose({"action": "见面"}, {"to": "周雨#8"}))
        result = self.choose({"action": "见面"}, {"to": "林晴#7", "outing": "观鸟"})
        self.assertEqual(result, {"pick": "105", "outing": "观鸟"})
        self.assertEqual(
            self.choose({"action": "邀请合拍短片"}, {"to": "周雨#8"}),
            {"pick": "108", "to": "周雨#8"},
        )

    def test_same_project_title_does_not_authorize_the_wrong_fee(self):
        invite = {"action": "接受合作邀请"}
        self.assertIsNone(self.choose(invite, {"to": "林晴#4"}))
        choices = self.sent[1][2]["可选对象"]
        self.assertEqual(len(set(choices)), 2)
        self.assertEqual(
            self.choose(invite, {"to": choices[1]}, flip_targets=True), {"pick": "107"}
        )
        self.assertIsNone(
            self.choose(invite, {"to": choices[0], "message": "接受邀请"})
        )
