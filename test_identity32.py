"""Regression tests for the identity selected in the social target phase."""

import unittest

from town import identity32, policy, social30


class SocialIdentity(unittest.TestCase):
    def test_offline_peer_comes_from_the_successful_target_even_without_a_letter(self):
        world = {"people": [{"id": 0, "name": "林月白"}, {"id": 1, "name": "闻江宁"}]}
        for action in social30.PAIR + ("end", "split"):
            for body in ("", "你好") if action in social30.PAIR else ("",):
                with self.subTest(action=action, body=body):
                    answer = {"pick": action + "1"}
                    target = {"to": "林月白#0"}
                    if body:
                        target["message"] = answer["message"] = body
                    row = {
                        "phases31": [
                            {"phase": "action", "raw": "{}"},
                            {
                                "phase": "target",
                                "raw": '{"to":"闻江宁#1"}',
                                "error": "无效",
                            },
                            {"phase": "target", "raw": policy.encode(target)},
                        ]
                    }
                    choice = {"pick": answer["pick"], "peers": [[1], [0]]}
                    self.assertEqual(
                        identity32.verify_peer(world, choice, row, answer), 0
                    )
                    choice["peers"].reverse()
                    with self.assertRaisesRegex(ValueError, "结算对象"):
                        identity32.verify_peer(world, choice, row, answer)
                    choice["peers"].reverse()
                    row["phases31"][-1]["raw"] = '{"to":"闻江宁#0"}'
                    with self.assertRaisesRegex(ValueError, "姓名"):
                        identity32.verify_peer(world, choice, row, answer)
                    row["phases31"].pop()
                    with self.assertRaisesRegex(ValueError, "有效对象回答"):
                        identity32.verify_peer(world, choice, row, answer)
        for pick in ("mail", "pass", "join1", "buy:8-5"):
            self.assertIsNone(identity32.verify_peer({}, {}, {}, {"pick": pick}))

    def test_only_an_obvious_wrong_greeting_or_placeholder_is_rejected(self):
        name = "陈秋实#83"
        for text in (
            "方南风#69，你好",
            "陈秋实（#69），你好",
            "亲爱的陈秋实#69：明天见。",
            "您好，方南风#83！",
            "方南风，你好。",
            "写给收件人的信。",
            "「本人写给对方的正文！」",
            " 自己写的正文... ",
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                identity32.check_message(name, text)
        for text in (
            "陈秋实#83，你好！我刚遇到方南风#69。",
            "陈秋实（#83），见字如晤。",
            "你好，陈秋实！",
            "方南风#69说他明天也会来。",
            "你见过方南风#69吗？",
            "明天，方南风会去市场。",
            "这是我写给收件人的信。",
            "",
        ):
            with self.subTest(text=text):
                identity32.check_message(name, text)
