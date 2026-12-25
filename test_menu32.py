"""Offline checks for balanced action menus and recipient-specific history."""

import json
import sqlite3
import unittest
from copy import deepcopy
from unittest.mock import patch

from town import (
    behavior30,
    choice31,
    menu32,
    plain31,
    policy,
    probe32b,
    server,
    social30,
)


def full_menu():
    rows = [*choice31.DIRECT.items(), *choice31.SINGLE.items()]
    for key, title in choice31.GROUPS.items():
        if key in (*social30.PAIR, "end", "split"):
            rows.append((key + "0", title + " · 林晴，朋友（#1）"))
            rows.append((key + "1", title + " · 周雨，朋友（#2）"))
        else:
            suffix = {
                "accept": ":4-1",
                "buy": ":3-2",
                "join": "2-1",
                "found": "0",
                "withdraw": ":1-3",
            }
            rows.append((key + suffix[key], title + "示例"))
    mapping = {str(i): key for i, (key, _) in enumerate(rows, 100)}
    obs = {
        "提示": social30.RULES,
        "本人本次意愿": "想了解邻居的近况。",
        "可选顶层字段及合法值": {"to": ["林晴#1", "周雨#2"], "goal": ["买房"]},
        "选项": [
            {"编号": str(i), "行动": title} for i, (_, title) in enumerate(rows, 100)
        ],
    }
    return plain31.prepare(
        choice31.build([{}, {"content": policy.encode(obs)}], mapping)
    )


class ActionMenu(unittest.TestCase):
    def test_every_family_gets_one_row_and_only_rows_reverse(self):
        menu = full_menu()
        normal = menu32.action_prompt(menu)
        expected = deepcopy(normal)
        text = normal[1]["content"]
        block = text.split("可选行动\n", 1)[1].split("\n\n", 1)[0]
        rows = block.splitlines()
        titles = choice31.DIRECT | choice31.GROUPS | choice31.SINGLE
        self.assertCountEqual(
            [row.split("】", 1)[0] for row in rows],
            ["【" + title for title in titles.values()],
        )
        for key, title in titles.items():
            self.assertEqual(text.count("【" + title + "】"), 1)
            self.assertIn("【" + title + "】" + menu32.EFFECTS[key], block)
        self.assertIn("林晴，朋友（#1）", text)
        self.assertIn("加入社团示例", text)
        expected[1]["content"] = text.replace(block, "\n".join(reversed(rows)), 1)
        self.assertEqual(menu32.action_prompt(menu, reverse=True), expected)

    def test_target_window_keeps_the_pledge_deadline_and_quantity(self):
        menu = full_menu()
        for key, quantity, other in (
            ("pledgeCash", "5币", "一餐"),
            ("pledgeMeal", "一餐", "5币"),
        ):
            with self.subTest(key=key):
                text = menu32.target_prompt(menu, key)[1]["content"]
                effect = next(
                    line
                    for line in text.splitlines()
                    if line.startswith("本次行动后果")
                )
                self.assertIn("明日晚市后", effect)
                self.assertIn(quantity, effect)
                self.assertNotIn(other, effect)
        self.assertNotIn("本次行动后果", menu["obs"])

    def test_history_must_match_delivery_to_this_resident(self):
        letter = [3, "林晴", "周末有空吗？"]
        people = [
            {"id": 0, "name": "林晴"},
            {"id": 1, "name": "周雨", "letters": [letter], "links": {"0": {"t": 68}}},
            {"id": 2, "name": "陈安"},
        ]
        event = {"kind": "message", "actor": 0, "peer": 1, "text": letter[2]}
        obs = {"来信": [], "可选顶层字段及合法值": {"to": ["林晴#0", "陈安#2"]}}
        case = {
            "day": 5,
            "person": 1,
            "messages": [{}, {"content": policy.encode(obs)}],
        }

        def source():
            db = sqlite3.connect(":memory:")
            db.execute("CREATE TABLE frames (id, day, model)")
            db.executemany(
                "INSERT INTO frames VALUES (1, ?, ?)",
                [
                    (3, server.pack({"evidence": [event]})),
                    (4, server.pack({"day": 4, "cfg": {}, "people": people})),
                ],
            )
            return db

        with patch.object(behavior30, "source", source):
            (restored,) = probe32b.with_history([case])
            self.assertEqual(restored["person"], event["peer"])
            shown = json.loads(restored["messages"][1]["content"])
            self.assertEqual(
                shown["来信"], [[3, "林晴#0", "过去收到的邀约附信", letter[2]]]
            )
            self.assertEqual(shown["本人对近期发信人的信任"], {"林晴#0": 68})
            self.assertEqual(json.loads(case["messages"][1]["content"]), obs)
            event["peer"] = 2
            with self.assertRaisesRegex(ValueError, "不能核实历史来信"):
                probe32b.with_history([case])
