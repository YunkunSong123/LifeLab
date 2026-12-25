"""Regressions for the misfiled job title and for ranked, numbered choices."""

import json
import unittest
from copy import deepcopy
from types import SimpleNamespace

from town import cognition17, daily40, format22, launch41, menu41, policy


class NumberedMenus(unittest.TestCase):
    def setUp(self):
        self.key = "210801/1/56/work"
        self.allowed = {"leisure": list(daily40.OPTIONS), "pool": ["合作", "独立"]}
        obs = {
            "选项": [
                {"编号": "781", "行动": "工匠"},
                {"编号": "950", "行动": "本次不参与"},
            ],
            "附加选项": self.allowed,
            "个人休闲": daily40.INSTRUCTION,
        }
        self.view = cognition17.Presentation(
            [
                {"role": "system", "content": ""},
                {"role": "user", "content": policy.encode(obs)},
            ],
            {"781": "job33", "950": "pass"},
            256,
        )
        format22.clarify(self.view, "work")
        self.validation = self.view, self.view.mapping.values(), self.allowed

    def request(self, send):
        plan = {"models": [{"model": str(i)} for i in range(5)]}
        session = menu41.MenuSession(
            {"initial": 5, "seed": 210801, "day": 0}, plan, None, send
        )
        session.context.validation = self.validation
        session.context.key = self.key
        result = session.request("0", deepcopy(self.view.messages), 256)
        return json.loads(result), session.context.validation_result

    def test_order_and_codes(self):
        original = deepcopy(self.view.messages)
        body, codes = menu41.prompt(self.key, original, 1)
        self.assertEqual(self.view.messages, original)
        self.assertEqual(list(codes.values()), list(daily40.OPTIONS))
        self.assertEqual(len(codes), 8)
        self.assertTrue(all(len(k) == 2 and k.isdigit() for k in codes))
        self.assertFalse(codes.keys() & self.view.mapping.keys())
        self.assertEqual(
            json.loads(body[1]["content"])["选项"],
            json.loads(original[1]["content"])["选项"],
        )
        self.assertNotEqual(codes, menu41.prompt("210802/1/56/work", original, 1)[1])
        for number in range(2, 9):
            retry, mapping = menu41.prompt(self.key, original, number)
            self.assertEqual(codes, mapping)
            self.assertNotIn("不附加其他字段", retry[0]["content"])
        for code, name in codes.items():
            for value in (code, int(code), name):
                raw = policy.encode({"pick": "781", "leisure": value})
                self.assertEqual(
                    json.loads(menu41.translate(raw, codes))["leisure"], name
                )

    def test_preserve_work_and_mark_only_bad_leisure_after_eight(self):
        def always_wrong(*args):
            return '{"pick":"781","leisure":"工匠"}'

        final, log = self.request(always_wrong)
        self.assertEqual(final, {"pick": "781"})
        self.assertEqual(len(log["menu41"]["wire"]), 8)
        self.assertEqual(log["answerNumber"], 8)
        self.assertEqual(menu41.missed_fields(log), ["leisure"])
        self.assertTrue(
            all(step["raw"] == always_wrong() for step in log["menu41"]["wire"])
        )

    def test_correction_and_explicit_decline_are_distinct_from_missing(self):
        for slot in ("work", "market"):
            self.key = f"210801/1/56/{slot}"

            def corrected(key, route, messages):
                if key.endswith("/1"):
                    return '{"pick":"781","leisure":"781"}'
                menu = json.loads(messages[1]["content"])["可选顶层字段及合法值"][
                    "leisure"
                ]
                code = next(item["编号"] for item in menu if item["活动"] == "不指定")
                return policy.encode({"pick": "950", "leisure": code})

            result, log = self.request(corrected)
            self.assertEqual(result, {"pick": "950", "leisure": "不指定"})
            self.assertEqual(log["answerNumber"], 2)
            self.assertFalse(menu41.missed_fields(log))
            result, log = self.request(lambda *args: '{"pick":"781"}')
            self.assertNotIn("leisure", result)
            self.assertFalse(menu41.missed_fields(log))

    def test_never_infer_invalid_or_disputed_decisions(self):
        bad = '{"pick":"781","leisure":"工匠"}'
        for other in (
            None,
            "",
            bad + " " * 1024,
            '{"pick":"781","pick":"781","leisure":"工匠"}',
            '{"pick":"781","leisure":"阅读"}',
            '{"pick":"950","leisure":"工匠"}',
            '{"pick":"999","leisure":"工匠"}',
            '{"pick":"781","leisure":"工匠","pool":"合作"}',
            '{"pick":"781","leisure":"工匠","pool":"错误"}',
            '{"pick":"781","leisure":"工匠","asset":"越权"}',
            '{"pick":"781","leisure":true}',
        ):
            with self.subTest(other=other):
                self.assertIsNone(
                    menu41.unanimous_draft(self.validation, [other] + [bad] * 7)
                )
        self.assertIsNone(menu41.unanimous_draft(self.validation, [bad] * 7))
        with self.assertRaisesRegex(ValueError, "连续无效回答"):
            self.request(lambda *args: '{"pick":"999","leisure":"工匠"}')

    def test_protect_old_journal(self):
        db = SimpleNamespace(
            execute=lambda sql: SimpleNamespace(
                fetchone=lambda: ('{"stage":"formal34"}',)
            )
        )
        with self.assertRaisesRegex(ValueError, "旧实验"):
            launch41.simulate(SimpleNamespace(db=db), None, None)
