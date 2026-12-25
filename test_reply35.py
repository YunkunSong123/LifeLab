"""Regression cases observed in the five-model branch, plus matched valid choices."""

import json
import unittest

from town import choice31, identity32, label32, neutral32, policy


class ReplyChecks(unittest.TestCase):
    def setUp(self):
        self.obs = {
            "本人": "闻江宁#73",
            "来信": [
                [
                    89,
                    "何一苇#34",
                    "何一苇#34向闻江宁#73求餐，仅请求，不自动赠餐",
                    "是否能赠送食物？",
                ]
            ],
        }

    def test_referenced_request_and_unsolicited_gift_are_distinct(self):
        body = "您好，我看到您之前请求赠餐的消息。我有余餐8份，今天已经吃了3次。"
        with self.assertRaisesRegex(ValueError, "来自其他人"):
            identity32.check_direction(self.obs, "pledgeMeal", "叶云舟#92", body)
        identity32.check_direction(self.obs, "pledgeMeal", "何一苇#34", body)
        identity32.check_direction(
            self.obs, "pledgeMeal", "叶云舟#92", "我明晚会赠你一餐。"
        )
        identity32.check_direction(self.obs, "mail", "叶云舟#92", body)

    def test_only_complete_current_menu_lines_map_to_their_real_action(self):
        menu = {
            "titles": {"meet": "见面", "give": "见面赠5币"},
            "groups": {"give": {"周一苇#93": "213"}},
        }
        line = "【见面】向一人提出当面交流，互选后见面"

        def normalize(value):
            return json.loads(
                label32.normalize(
                    menu, policy.encode({"action": value}), effects=neutral32.EFFECTS
                )
            )["action"]

        self.assertEqual(normalize(line), "见面")
        self.assertEqual(
            normalize("【见面赠5币】互选见面后给对方5币，需有足够余额。可选 周一苇#93"),
            "见面赠5币",
        )
        for invalid in (
            line + "取消",
            line[:-1],
            "【见面】互选后赠款",
            "【见面赠5币】互选见面后给对方5币，需有足够余额。可选 周一苇#92",
        ):
            self.assertEqual(normalize(invalid), invalid)

    def test_integer_menu_code_has_no_coercion_or_imputed_amount(self):
        from town import cognition17, launch28

        view = cognition17.Presentation([], {"454": "1", "717": "pass"}, 256)

        def validate(raw):
            return launch28.normalize(
                view, raw, view.mapping.values(), {}, typed_codes=True
            )

        self.assertEqual(
            json.loads(validate('{"pick":454,"asset":null}')), {"pick": "454"}
        )
        for invalid in (
            '{"pick":454.0}',
            '{"pick":54}',
            '{"pick":true}',
            '{"pick":454,"pick":717}',
            '{"pick":454,"asset":"升级"}',
        ):
            with self.assertRaises(ValueError):
                validate(invalid)

    def test_food_roles(self):
        with self.assertRaisesRegex(ValueError, "自己给对方"):
            identity32.check_direction(
                self.obs,
                "askFood",
                "何一苇#34",
                "如果方便，我可以提供一份食物作为回应。",
            )
        for text in (
            "感谢您的邀约，是否能赠送食物？",
            "我可以提供一份食物作为回应，但今天能否先给我一餐？",
        ):
            identity32.check_direction(self.obs, "askFood", "何一苇#34", text)

    def test_project_terms(self):
        with self.assertRaisesRegex(ValueError, "退费"):
            choice31.check_project("邀请合拍短片，放映费用各出1币，若撤回，各退还1币。")
        for text in ("未售出不退款。", "可以退款吗？", "我们各出1币，不可退还。"):
            choice31.check_project(text)
        with self.assertRaisesRegex(ValueError, "发起新项目"):
            identity32.check_direction(
                self.obs, "film", "夏云舟#20", "如果方便，我可以接受并出1币。"
            )
        identity32.check_direction(
            self.obs, "preserve", "夏云舟#20", "我想邀请你合办果酱课。"
        )

    def test_distracting_history_is_excluded_without_guessing(self):
        menu = {
            "obs": {
                **self.obs,
                "提示": "按实际名单选择。",
                "本人最近发出": [[87, "陈之遥#35", "短片", "问候"]],
            },
            "titles": {"meet": "见面"},
            "groups": {"meet": {"周一苇#93": "431", "方予安#5": "214"}},
            "details": {"meet": ["周一苇#93", "方予安#5"]},
            "outings": ["散步"],
        }
        corrected = neutral32.retry_target(menu, "meet")[1]["content"]
        self.assertNotIn("陈之遥#35", corrected)
        for answer in ({"to": "周一苇#93"}, {"to": "方予安#5"}, {"cancel": True}):
            self.assertIn(policy.encode(answer), corrected)
        with self.assertRaisesRegex(ValueError, "可选对象"):
            choice31.assemble(menu, "meet", {}, '{"to":"陈之遥#35"}', checked=True)
