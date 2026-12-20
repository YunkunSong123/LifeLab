"""Only a complete, unambiguous copy of a goal choice may be unwrapped."""

import json
import unittest
from unittest.mock import patch

from town import choice31, decision31, label32, policy, society
from town.v49g import goals


class CopiedGoal(unittest.TestCase):
    def setUp(self):
        self.book = {"90": "维持生活", "12": "买房"}

    def test_exact_match_preserves_other_values(self):
        for code in (90, "90"):
            item = {"编号": code, "选项": "维持生活"}
            raw = policy.encode(
                {"action": "15", "reflection": "今日记录", "goal": [item]}
            )
            self.assertEqual(
                json.loads(goals.canonical_goal(raw, self.book)),
                {"action": "15", "reflection": "今日记录", "goal": "90"},
            )

    def test_never_guess_or_ignore_invalid_values(self):
        item = {"编号": "90", "选项": "维持生活"}
        for value in (
            [item, item],
            [],
            item,
            ["90"],
            [{"编号": "90"}],
            [{"选项": "维持生活"}],
            [dict(item, 编号="12")],
            [dict(item, 选项="维持生活 ")],
            [dict(item, 编号=True)],
            [dict(item, 编号=90.0)],
            [dict(item, 编号="00")],
            [dict(item, to=2)],
        ):
            with self.subTest(value=value):
                raw = policy.encode({"goal": value})
                self.assertEqual(goals.canonical_goal(raw, self.book), raw)
                with self.assertRaises(ValueError):
                    society.validate_fields(
                        {"goal": value}, {"goal": list(self.book.values())}
                    )
        for raw in (
            '{"goal":[{"编号":"90","编号":"12","选项":"买房"}]}',
            '{"goal":[],"goal":[]}',
        ):
            with self.assertRaises(ValueError):
                goals.canonical_goal(raw, self.book)

    def test_scope_and_legacy_replay(self):
        menu = {"titles": {}, "codes44": {"goal": self.book}}
        raw = '{"goal":[{"编号":"12","选项":"买房"}]}'

        def replay(row):
            return choice31.parse(label32.normalize(menu, raw))["goal"]

        with (
            patch.object(decision31, "replay", replay),
            goals.protocol({"210801": 337, "210802": 1}),
        ):
            for key in (
                "210801/336/1/social",
                "210801/337/1/work",
                "210801/337/1/market",
            ):
                self.assertIsInstance(decision31.replay({"key": key}), list)
            for key in (
                "210801/337/1/social",
                "210801/365/1/social",
                "210802/1/2/social",
            ):
                self.assertEqual(decision31.replay({"key": key}), "12")
            self.assertEqual(label32.normalize(menu, raw), raw)

    def test_no_other_field_is_unwrapped(self):
        for name in (
            "action",
            "to",
            "act",
            "outing",
            "mood",
            "aid",
            "give",
            "reflection",
        ):
            raw = policy.encode({name: [{"编号": "90", "选项": "维持生活"}]})
            self.assertEqual(goals.canonical_goal(raw, self.book), raw)
