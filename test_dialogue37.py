"""Offline checks for the correspondence rules, including actual two-step prompts."""

import json
import unittest
from unittest.mock import Mock

from town import (
    choice31,
    cognition17,
    dialogue37,
    engine,
    neutral32,
    policy,
    roles34,
    social30,
)


class Dialogue(unittest.TestCase):
    def setUp(self):
        self.world = engine.create(3, 30, {"social30": True, "dialogue37": True})
        self.world.update(day=1, evidence=[])
        self.a, self.b, self.c = self.world["people"]
        for person in self.world["people"]:
            person.update(age=25, sick=False, care=0, meals=2, staff=[], energy=70)

    def send(self, sender, peer, action, text=""):
        choice = {"extras": {"to": social30.label(peer)}}
        self.assertTrue(social30.direct(self.world, sender, action, text, choice))
        return choice["通信"]

    def view(self, sender):
        menu = {"pass": "本次不参与"}
        fields = social30.menu_for(self.world, sender, menu)
        mapping = {str(n): pick for n, pick in enumerate(menu, 100)}
        obs = {
            "可选顶层字段及合法值": fields,
            "选项": [
                {"编号": code, "行动": menu[pick]} for code, pick in mapping.items()
            ],
        }
        view = cognition17.Presentation([{"role": "system"}], mapping, None)
        social30.present(view, self.world, sender, obs)
        roles34.clarify(obs)
        view.messages.append({"role": "user", "content": policy.encode(obs)})
        return view

    def test_duplicate_window_is_per_recipient_and_ignores_surface_edits(self):
        text = "周五一起做ABC蛋糕吗？"
        self.assertEqual(self.send(self.a, self.b, "mail", text), "已送达")
        self.world["day"] = 8
        for variant in (
            text,
            "周五， 一起做ａｂｃ蛋糕吗！",
            "周五一\u200b起做abc蛋糕吗",
        ):
            self.assertIn(
                dialogue37.REPEAT, self.send(self.a, self.b, "askFood", variant)
            )
        self.assertEqual(len(self.b["unread30"]), 1)
        self.assertEqual(self.send(self.a, self.c, "mail", text), "已送达")
        self.assertEqual(self.send(self.a, self.b, "pledgeMeal"), "已送达")
        self.assertEqual(len(self.world["pledges30"]), 1)
        self.world["day"] = 9
        self.assertEqual(self.send(self.a, self.b, "mail", text), "已送达")
        self.assertNotEqual(dialogue37.digest("1.5币"), dialogue37.digest("15币"))

    def test_project_exclusion_is_bidirectional_by_type_until_sale_or_expiry(self):
        self.send(self.a, self.b, "film")
        project = self.world["projects30"]["1-0"]
        self.world["day"] = project["until"]
        for status in ("邀请", "在售"):
            project["status"] = status
            for sender, peer in ((self.a, self.b), (self.b, self.a)):
                view = self.view(sender)
                groups = choice31.build(view.messages, view.mapping)["groups"]
                self.assertNotIn(social30.label(peer), groups["film"])
                self.assertIn(social30.label(self.c), groups["film"])
                self.assertIn(social30.label(peer), groups["preserve"])
                self.assertIn(dialogue37.ACTIVE, self.send(sender, peer, "film"))
        self.assertEqual(len(self.world["projects30"]), 1)
        self.assertEqual(self.send(self.b, self.a, "preserve"), "已送达")
        project["status"] = "售出"
        self.assertEqual(self.send(self.a, self.b, "film"), "已送达")
        self.world["day"] += 4
        self.assertEqual(self.send(self.b, self.a, "film"), "已送达")

    def test_one_duplicate_retry_then_the_author_decides(self):
        old, new = "星期五去骑车吗？", "预报周五下雨，改周日好吗？"
        peer = social30.label(self.b)
        self.send(self.a, self.b, "mail", old)
        self.world["day"] = 2
        view = self.view(self.a)
        repeated = {"to": peer, "message": old}
        for answer in ({"cancel": True}, {"to": peer, "message": new}, repeated):
            with self.subTest(answer=answer):
                replies = [{"action": "写信"}, repeated, answer]
                send = Mock(side_effect=[policy.encode(reply) for reply in replies])
                raw, trace = choice31.decide(
                    view, send, attempts=8, plain=True, checked=True, display=neutral32
                )
                prompts = [call.args for call in send.call_args_list]
                self.assertEqual(
                    [(phase, n) for phase, n, _ in prompts],
                    [("action", 1), ("target", 1), ("target", 2)],
                )
                self.assertTrue(trace[1]["error"].startswith(dialogue37.REPEAT))
                self.assertIn(dialogue37.REPEAT, prompts[-1][2][0]["content"])
                for _, _, messages in prompts:
                    prompt = policy.encode(messages)
                    self.assertNotIn(old, prompt)
                    self.assertNotIn(dialogue37.digest(old), prompt)
                result = json.loads(view.decode(raw))
                if "cancel" in answer:
                    self.assertEqual(result, {"pick": "pass"})
                else:
                    self.assertEqual(result, {"pick": "mail", **answer})
        self.assertIn(dialogue37.REPEAT, self.send(self.a, self.b, "mail", old))
        self.assertEqual(len(self.b["unread30"]), 1)

    def test_new_correspondence_and_continuations_are_not_old_mail(self):
        text = "开头" + "字" * 1398 + "续页结尾"
        self.send(self.a, self.b, "mail", text)
        self.send(self.c, self.b, "mail", "另一位来信")
        for expected in (
            [text[:1400] + "…（后续下次显示）"],
            ["续页结尾", "另一位来信"],
        ):
            view = self.view(self.b)
            obs = choice31.build(view.messages, view.mapping)["obs"]
            self.assertEqual([entry[3] for entry in obs["来信"]], expected)
            social30.read_mail(self.b)
        view = self.view(self.b)
        obs = choice31.build(view.messages, view.mapping)["obs"]
        self.assertEqual(obs["来信"], [])
        self.assertEqual(obs["上次已读来信"], [row[:3] for row in self.b["mail30"]])
        self.assertNotIn("续页结尾", policy.encode(obs))
        self.send(self.c, self.b, "mail", "今天的新消息")
        view = self.view(self.b)
        obs = choice31.build(view.messages, view.mapping)["obs"]
        self.assertEqual([entry[3] for entry in obs["来信"]], ["今天的新消息"])
