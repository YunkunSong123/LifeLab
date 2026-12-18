"""Visible mail should distinguish a historical proposal from an active obligation."""

import unittest
from copy import deepcopy
from types import SimpleNamespace

from town import roles34, social30


class VisibleRoles(unittest.TestCase):
    def setUp(self):
        status = {"sick": False, "meals": 2, "job": ""}
        self.sender = {**status, "id": 0, "name": "林月白", "links": {}}
        self.peer = {**status, "id": 1, "name": "陈秋实", "links": {}}
        self.world = {"day": 8, "people": [self.sender, self.peer], "evidence": []}

    def send(self, key, body=""):
        choice = {"extras": {"to": "陈秋实#1"}}
        social30.direct(self.world, self.sender, key, body, choice)
        self.assertEqual(choice["通信"], "已送达")

    def visible(self, person):
        before = deepcopy(self.world)
        obs = {"日": self.world["day"], "选项": [], "可选顶层字段及合法值": {}}
        social30.present(SimpleNamespace(messages=[{}]), self.world, person, obs)
        roles34.clarify(obs)
        self.assertEqual(self.world, before)
        return obs

    def test_empty_requests_and_invitations_keep_their_roles_on_both_sides(self):
        for key, expected in (
            ("askFood", "林月白#0向陈秋实#1求餐"),
            ("askWork", "求职者林月白#0请陈秋实#1帮忙找工作"),
            ("askCare", "林月白#0向陈秋实#1请求病中照护"),
            ("jobLead", "林月白#0向陈秋实#1分享用工消息，供第9日求职参考"),
            ("film", "林月白#0曾邀请陈秋实#1合办短片放映"),
            ("preserve", "林月白#0曾邀请陈秋实#1合办果酱教学"),
        ):
            with self.subTest(key=key):
                self.send(key)
                incoming = self.visible(self.peer)["来信"][0]
                outgoing = self.visible(self.sender)["本人最近发出"][-1]
                self.assertEqual(incoming, [8, "林月白#0", outgoing[2], ""])
                self.assertEqual(outgoing, [8, "陈秋实#1", incoming[2], ""])
                self.assertIn(expected, incoming[2])
                if key in social30.PROJECTS:
                    self.assertIn("原接受期第9日至第11日", incoming[2])
                    self.assertIn("各付1币", incoming[2])
                social30.read_mail(self.peer)

    def test_late_reading_does_not_move_the_due_date_or_revive_a_pledge(self):
        self.send("pledgeMeal")
        self.world["day"] = 9
        for person in (self.sender, self.peer):
            pending = self.visible(person)["待履约"][0]
            self.assertEqual(pending[:3], [9, "林月白#0", "陈秋实#1"])
            self.assertIn("第9日晚市后由林月白#0向陈秋实#1赠送一餐", pending[3])
        self.world["pledges30"].clear()
        self.world["day"] = 15
        social30.read_mail(self.peer)
        shown = self.visible(self.peer)
        self.assertFalse(shown["待履约"])
        self.assertEqual(shown["来信"][0][3], "")
        self.assertIn("原承诺，第9日", shown["来信"][0][2])
        self.assertNotIn("明日", shown["来信"][0][2])
        self.assertEqual(self.visible(self.peer), shown)

    def test_long_message_continuation_and_sender_summary_are_untouched(self):
        text = "明天的约定。" * 500
        self.send("pledgeCash", text)
        sent = self.visible(self.sender)["本人最近发出"][0]
        self.assertEqual(sent[3], text[:160] + "…（摘要）")
        for index in range(3):
            raw_page, _ = social30.inbox(self.peer)
            shown = self.visible(self.peer)["来信"][0]
            self.assertEqual(shown[3], raw_page[0][3])
            self.assertEqual(shown[2], sent[2] + ("（续）" if index else ""))
            self.assertIn("第9日晚市后由林月白#0向陈秋实#1赠送5币", shown[2])
            social30.read_mail(self.peer)
            self.world["day"] += 1
        self.assertFalse(self.peer["unread30"])
        self.assertEqual(self.world["evidence"][0]["text"], text)
