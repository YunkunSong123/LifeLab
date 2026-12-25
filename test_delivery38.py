"""Offline settlement checks for structured interactions and inactive residents."""

import unittest
from copy import deepcopy
from types import SimpleNamespace

from town import engine, feedback20, feedback30, policy, roles34, social30


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.world = engine.create(
            5, 38, {"social30": True, "dialogue37": True, "simple38": True}
        )
        self.world.update(day=1, evidence=[], ledger=[])
        self.a, self.b, self.c, self.d, self.e = self.world["people"]
        for p in self.world["people"]:
            p.update(
                age=25,
                energy=70,
                sick=False,
                meals=2,
                care=0,
                staff=[],
                cash=20,
                balance=[],
                impulse=0,
                minutes={},
                missed_meals=0,
                missed=False,
            )

    def choice(self, pick, *people):
        extras = {
            key: social30.label(person)
            for key, person in zip(social30.RECIPIENT_FIELDS, people)
        }
        return {
            "kind": "choice",
            "actor": 0,
            "slot": "social",
            "pick": pick,
            "source": "valid",
            "extras": extras,
        }

    def visible(self, person):
        obs = {}
        view = SimpleNamespace(messages=[{}])
        social30.present(view, self.world, person, obs)
        roles34.clarify(obs)
        return obs

    def test_single_decision_three_deliveries_and_one_receipt(self):
        peers = [self.c, self.b, self.d]
        names = [social30.label(q) for q in peers]
        signal = "问候 · 开心"
        choice = self.choice("mail", *peers)
        self.world["evidence"].append(choice)
        self.assertTrue(social30.direct(self.world, self.a, "mail", signal, choice))
        events = self.world["evidence"][1:]
        self.assertEqual([e["peer"] for e in events], [2, 1, 3])
        for peer, event in zip(peers, events, strict=True):
            self.assertEqual(
                event,
                {
                    "kind": "message",
                    "actor": 0,
                    "peer": peer["id"],
                    "action": "mail",
                    "text": signal,
                },
            )
            obs = self.visible(peer)
            self.assertTrue(obs["简化社交"])
            self.assertEqual(
                obs["来信"], [[1, social30.label(self.a), "社交表达", signal]]
            )
            self.assertNotIn("写信", policy.encode(obs))
            self.assertNotIn("正文", policy.encode(obs))
            self.assertEqual(obs["本人对近期发信人的信任"][social30.label(self.a)], 50)
            self.assertEqual((peer["impulse"], peer["links"]), (0, {}))
        self.assertNotIn("unread30", self.e)
        session = SimpleNamespace(
            log={"38/1/0/social": {}}, routes=["test"], replaying=False
        )
        feedback20.close_day(self.world, session)
        receipt = session.log["38/1/0/social"]["receipt"]
        self.assertEqual(
            receipt,
            {
                "日": 1,
                "意向": "社交表达",
                "对象": names[0],
                "收件人": names,
                "表达": signal,
                "结果": "已送达",
                "通信": "已送达",
            },
        )
        self.assertEqual(receipt, self.a["lastSettlement"]["social"])
        with self.assertRaisesRegex(ValueError, "回执"):
            feedback30.supplement(
                self.world, self.a, choice, {**receipt, "收件人": names[:1]}
            )

    def test_repeated_signals_are_queued_and_shown_once_per_page(self):
        for day in range(1, 6):
            self.world["day"] = day
            choice = self.choice("mail", self.b)
            social30.direct(self.world, self.a, "mail", "感谢", choice)
            self.assertEqual(choice["通信"], "已送达")
            self.assertEqual(
                choice["directReceipt"]["收件人"], [social30.label(self.b)]
            )
        self.assertEqual(len(self.visible(self.b)["来信"]), 4)
        self.assertEqual(self.visible(self.b)["未读信件或续页数"], 1)
        social30.read_mail(self.b)
        self.assertEqual(self.visible(self.b)["来信"][0][0], 5)
        social30.read_mail(self.b)
        self.assertEqual(self.visible(self.b)["来信"], [])
        self.assertEqual(self.visible(self.b)["上次已读来信"][0][0], 5)
        social30.direct(self.world, self.b, "mail", "感谢", self.choice("mail", self.a))
        self.assertEqual(self.a["unread30"][0][-1], "感谢")

    def test_only_mail_allows_contiguous_unique_recipients(self):
        menu = {}
        fields = social30.menu_for(self.world, self.a, menu)
        self.assertEqual(menu["mail"], social30.SIMPLE_MAIL)
        self.assertEqual(fields["to"], fields["to2"])
        self.assertEqual(fields["to"], fields["to3"])
        b, c, d, e = fields["to"]
        for answer in (
            {"pick": "mail", "to": b, "to3": c, "message": "问候"},
            {"pick": "mail", "to": b, "to2": c, "to3": b, "message": "问候"},
            {"pick": "mail", "to": b, "to2": c, "to3": d, "to4": e, "message": "问候"},
            {"pick": "pledgeMeal", "to": b, "to2": c},
            {"pick": "film", "to": b, "to2": c},
            {"pick": "pass", "to2": b},
        ):
            with self.subTest(answer=answer), self.assertRaises(ValueError):
                social30.validate(answer)
        for pick, text in (("mail", "自己写的文字"), ("askFood", "问候")):
            with self.assertRaises(ValueError):
                social30.direct(
                    self.world, self.a, pick, text, self.choice(pick, self.b)
                )
        self.assertFalse(self.world["evidence"])

    def test_no_partial_delivery_to_or_from_an_inactive_resident(self):
        self.c["alive"] = False
        options = social30.menu_for(self.world, self.a, {})
        for key in social30.RECIPIENT_FIELDS:
            self.assertNotIn(social30.label(self.c), options[key])
        menu = {"meet0": "见面"}
        self.assertEqual(social30.menu_for(self.world, self.c, menu), {})
        self.assertEqual(menu, {})
        before = deepcopy(self.world)
        with self.assertRaises(ValueError):
            social30.direct(
                self.world, self.a, "mail", "问候", self.choice("mail", self.b, self.c)
            )
        with self.assertRaises(ValueError):
            social30.direct(
                self.world, self.c, "mail", "问候", self.choice("mail", self.a)
            )
        with self.assertRaises(ValueError):
            social30.deliver(self.world, self.a, self.c, "mail", "问候", {})
        with self.assertRaises(ValueError):
            social30.direct(self.world, self.a, "film", "", self.choice("film", self.c))
        self.assertEqual(self.world, before)

    def test_project_requires_live_members_and_buyer(self):
        social30.direct(self.world, self.a, "film", "", self.choice("film", self.b))
        reverse = self.choice("film", self.a)
        social30.direct(self.world, self.b, "film", "", reverse)
        self.assertIn("项目在途", reverse["通信"])
        self.world["day"] = 2
        item = self.world["projects30"]["1-0"]
        for status, pick, actor, inactive in (
            ("邀请", "accept:1-0", self.b, self.a),
            ("邀请", "accept:1-0", self.b, self.b),
            ("在售", "buy:1-0", self.c, self.a),
            ("在售", "buy:1-0", self.c, self.b),
            ("在售", "buy:1-0", self.c, self.c),
        ):
            with self.subTest(pick=pick, inactive=inactive["id"]):
                item["status"] = status
                menu = {}
                social30.menu_for(self.world, actor, menu)
                self.assertIn(pick, menu)
                inactive["alive"] = False
                menu = {}
                social30.menu_for(self.world, actor, menu)
                self.assertNotIn(pick, menu)
                before = deepcopy(self.world)
                with self.assertRaises(ValueError):
                    social30.project(self.world, actor, pick, {})
                self.assertEqual(self.world, before)
                inactive["alive"] = True

    def test_cancelled_obligation_keeps_evidence_but_no_new_notice_for_dead(self):
        social30.direct(
            self.world, self.a, "pledgeCash", "", self.choice("pledgeCash", self.b)
        )
        self.world["day"] = 2
        self.b.update(alive=False, notice30=[[1, [], "旧通知"]])
        social30.settle_promises(self.world)
        self.assertFalse(self.world["pledges30"])
        self.assertEqual(self.b["notice30"], [[1, [], "旧通知"]])
        self.assertIn("取消", self.a["notice30"][-1][2])
        self.assertIn("取消", self.world["evidence"][-1]["result"])
        self.assertFalse(self.world["ledger"])
