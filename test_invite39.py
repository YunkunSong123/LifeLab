"""Offline checks of invitation consent, eligibility and appointment scheduling."""

import json
import unittest
from types import SimpleNamespace

from town import (
    choice31,
    cognition17,
    engine,
    feedback20,
    identity32,
    invite39,
    policy,
    social30,
)


class InvitationTests(unittest.TestCase):
    def setUp(self):
        self.w = engine.create(
            16, 39, {"social30": True, "simple38": True, "invite39": True}
        )
        self.w.update(day=1, evidence=[], invites39=[])
        self.people = self.w["people"]
        self.a, self.b, self.c = self.people[:3]
        for p in self.people:
            p.update(
                busy=1080,
                bedtime=1380,
                sick=False,
                care=0,
                care_left=0,
                impulse=0,
                meet=None,
                hours=0,
                staff=[],
            )

    def events(self):
        return [row["event"] for row in self.w["evidence"] if row["kind"] == "invite39"]

    def next_day(self):
        self.w["day"] += 1
        self.w["evidence"] = []
        for p in self.people:
            p.update(meet=None, busy=1080)
        invite39.clean(self.w)

    def know(self, *, friends=False):
        for p, q in ((self.a, self.b), (self.b, self.a)):
            engine.link(p, q).update(count=1, friend=friends)

    def invite(self, action="meet", sender=0, receiver=1, *, mutual=False):
        matches = {sender: (receiver, action, "")}
        if mutual:
            matches[receiver] = sender, action, ""
        proposals = {i: (action + "0", "", [], {"extras": {}}) for i in matches}
        invite39.resolve(self.w, [], 1080, proposals, matches, None)
        return proposals

    def decide(self, actor, menu, *answers):
        obs = {
            "本人": social30.label(self.people[actor]),
            "日": self.w["day"],
            "简化社交": True,
            "提示": "",
            "来信": [],
            "本人最近发出": [],
            "可选顶层字段及合法值": {"outing": ["散步"]},
        }
        invite39.present(self.w, self.people[actor], obs)
        options = {"pass": "本次不参与", **menu}
        mapping = {str(i + 100): pick for i, pick in enumerate(options)}
        obs["选项"] = [
            {"编号": num, "行动": options[pick]} for num, pick in mapping.items()
        ]
        messages = [
            {"role": "system", "content": ""},
            {"role": "user", "content": policy.encode(obs)},
        ]
        view = cognition17.Presentation(messages, mapping, None, policy.UNLIMITED)
        stream = iter(answers)
        raw, trace = choice31.decide(view, lambda *_: policy.encode(next(stream)))
        answer = json.loads(view.decode(raw))
        return answer, {"messages": messages, "phases31": trace}

    def reply(self, actor, choices):
        answer, row = self.decide(actor, {}, choices, {"action": "本次不参与"})
        self.assertEqual(answer["pick"], "pass")
        session = SimpleNamespace(
            routes=[None] * len(self.people),
            log={f"39/{self.w['day']}/{actor}/social": row},
        )
        invite39.process_replies(self.w, {actor: ("pass", "", [], {})}, session)

    def test_cross_group_friends_require_prior_meeting_and_explicit_consent(self):
        self.invite("friend")
        self.assertFalse(self.w["invites39"])
        self.know()
        self.invite("friend")
        self.assertFalse(engine.friends(self.w, self.a))
        obs = {"提示": ""}
        invite39.present(self.w, self.b, obs)
        self.assertFalse(obs["待回应邀约"])
        self.next_day()
        self.reply(1, {"0": "接受"})
        self.assertEqual(self.events(), ["accepted", "friends"])
        self.assertEqual(engine.friends(self.w, self.a), [1])
        self.assertEqual(engine.friends(self.w, self.b), [0])
        self.assertEqual(self.a["links"]["1"]["count"], 1)
        self.assertIsNone(self.b["meet"])
        self.assertFalse(self.w["invites39"])

    def test_decline_is_not_consent_and_no_resubmission_while_pending(self):
        self.know()
        self.invite("friend")
        self.next_day()
        for p, q in ((self.a, self.b), (self.b, self.a)):
            menu = {"meet0": "见面", "friend0": "提议交友"}
            invite39.extend_menu(self.w, p, [q], menu)
            self.assertNotIn("friend0", menu)
            self.assertNotIn("meet0", menu)
            self.assertEqual("withdraw:1-0" in menu, p is self.a)
        self.reply(1, {"0": "婉拒"})
        self.assertEqual(self.events(), ["declined"])
        self.assertFalse(self.w["invites39"])
        self.assertFalse(engine.friends(self.w, self.b))

    def test_two_response_days_and_expiration(self):
        self.invite()
        for _ in range(2):
            self.next_day()
            self.reply(1, {})
            self.assertEqual(self.events(), ["deferred"])
            invite39.clean(self.w, closing=True)
        self.assertEqual(self.events(), ["deferred", "expired"])
        self.assertFalse(self.w["invites39"])
        self.assertIsNone(self.a["meet"])

    def test_withdrawal_overrides_acceptance_and_stops_scheduled_meeting(self):
        self.invite()
        self.next_day()
        _, row = self.decide(1, {}, {"0": "接受"}, {"action": "本次不参与"})
        session = SimpleNamespace(
            routes=[None, None],
            log={"39/2/0/social": {}, "39/2/1/social": row},
        )
        withdraw = ("withdraw:1-0", "", [], {})
        proposals = {0: withdraw, 1: ("pass", "", [], {})}
        invite39.resolve(self.w, self.people, 1080, proposals, {}, session)
        self.assertEqual(self.events(), ["cancelled"])
        self.assertFalse(self.w["invites39"])
        self.invite(mutual=True)
        cancel = ("withdraw:2-0", "", [], {})
        invite39.resolve(self.w, self.people, 1080, {1: cancel}, {}, None)
        self.assertEqual(self.events(), ["cancelled", "mutual", "cancelled"])
        self.assertIsNone(self.a["meet"])

    def test_accepted_dates_count_only_on_actual_meeting(self):
        self.know(friends=True)
        self.invite("date")
        self.next_day()
        self.reply(1, {"0": "接受"})
        self.assertFalse(self.a["dates"])
        invite39.schedule(self.w, self.people, 1080)
        self.assertEqual(self.a["dates"], {"1": 1})
        self.assertIsNone(self.a["partner"])
        self.next_day()
        self.invite("date", mutual=True)
        invite39.schedule(self.w, self.people, 1080)
        self.assertEqual(self.events(), ["mutual", "met"])
        self.assertEqual((self.a["partner"], self.b["partner"]), (1, 0))
        self.assertEqual(self.b["dates"], {"0": 2})
        self.assertFalse(self.w["ledger"])

    def test_meeting_proposal_never_implies_consent_to_a_date(self):
        self.know(friends=True)
        proposals = {
            0: ("meet0", "", [], {"extras": {}}),
            1: ("date0", "", [], {"extras": {}}),
        }
        matches = {0: (1, "meet", ""), 1: (0, "date", "")}
        invite39.resolve(self.w, self.people, 1080, proposals, matches, None)
        self.assertNotIn("mutual", self.events())
        self.assertIsNone(self.a["meet"])
        self.assertEqual(self.a["dates"], {})
        self.assertEqual(self.b["dates"], {})

    def test_date_cancelled_if_friendship_ends_before_appointment(self):
        self.know(friends=True)
        self.invite("date", mutual=True)
        self.a["links"]["1"]["friend"] = False
        self.b["links"]["0"]["friend"] = False
        invite39.schedule(self.w, self.people, 1080)
        invite39.clean(self.w)
        self.assertEqual(self.events(), ["mutual", "cancelled"])
        self.assertFalse(self.w["invites39"])
        self.assertFalse(self.a["dates"])
        self.assertIsNone(self.a["meet"])

    def test_scheduling_honors_health_care_work_sleep_and_deadline(self):
        self.invite(mutual=True)
        for changes in (
            {"sick": True},
            {"care_left": 30},
            {"busy": 1140},
            {"bedtime": 1110},
        ):
            backup = {k: self.a[k] for k in changes}
            self.a.update(changes)
            invite39.schedule(self.w, self.people, 1080)
            self.assertIsNone(self.a["meet"])
            self.a.update(backup)
        self.next_day()
        invite39.schedule(self.w, [self.b], 1080)
        invite39.clean(self.w, closing=True)
        self.assertFalse(self.w["invites39"])
        self.assertEqual(self.events(), ["unscheduled"])

    def test_multiple_acceptances_cannot_double_book_the_same_person(self):
        self.invite(sender=0)
        self.invite(sender=2)
        self.next_day()
        self.reply(1, {"0": "接受", "2": "接受"})
        invite39.schedule(self.w, self.people, 1080)
        first = self.b["meet"]
        self.assertIn(first, (0, 2))
        self.assertEqual(len(self.w["invites39"]), 1)
        for p in self.people:
            p["busy"] = 1230
        invite39.schedule(self.w, self.people, 1230)
        self.assertEqual(self.b["meet"], first)
        self.next_day()
        invite39.schedule(self.w, self.people, 1080)
        self.assertEqual(self.b["meet"], 2 - first)
        self.assertFalse(self.w["invites39"])
        self.assertFalse(self.w["ledger"])

    def test_scheduled_meeting_does_not_authorize_a_separate_gift(self):
        self.know(friends=True)
        self.invite()
        self.next_day()
        self.reply(1, {"0": "接受"})
        proposals = {
            0: ("give0", "", [self.b], {"extras": {}}),
            1: ("pass", "", [], {}),
        }
        matches = {0: (1, "give", "")}
        invite39.resolve(self.w, self.people, 1080, proposals, matches, None)
        self.assertEqual(self.events(), ["accepted", "met"])
        self.assertEqual(self.a["meet"], 1)
        self.assertFalse(self.w["ledger"])
        self.assertEqual((self.a["cash"], self.b["cash"]), (100, 100))

    def test_mixed_meeting_and_gift_cannot_overrun_bedtime_or_charge(self):
        self.know(friends=True)
        self.a.update(busy=1230, bedtime=1290, outing="电影")
        self.b.update(busy=1230, bedtime=1380, outing="电影")
        proposals = {
            0: ("meet0", "", [self.b], {"extras": {"outing": "电影"}}),
            1: ("give0", "", [self.a], {"extras": {"outing": "电影"}}),
        }
        matches = {0: (1, "meet", ""), 1: (0, "give", "")}
        invite39.resolve(self.w, [self.a, self.b], 1230, proposals, matches, None)
        self.assertIsNone(self.a["meet"])
        self.assertIsNone(self.b["meet"])
        self.assertFalse(any(e["kind"] == "meeting" for e in self.w["evidence"]))
        self.assertFalse(self.w["ledger"])
        self.assertEqual((self.a["cash"], self.b["cash"]), (100, 100))

    def test_scheduled_meeting_cannot_be_reported_as_a_referral(self):
        self.know(friends=True)
        self.a["staff"] = [2]
        self.invite()
        self.next_day()
        self.reply(1, {"0": "接受"})
        choice = {
            "kind": "choice",
            "actor": 0,
            "slot": "social",
            "pick": "refer0",
            "peers": [[1]],
            "extras": {},
        }
        proposals = {0: ("refer0", "", [self.b], choice), 1: ("pass", "", [], {})}
        invite39.resolve(
            self.w, self.people, 1080, proposals, {0: (1, "refer", "")}, None
        )
        self.assertEqual(self.events(), ["accepted", "met"])
        self.assertEqual(self.a["meet"], 1)
        self.assertIsNone(self.b["ref"])
        receipt = feedback20.social(self.w, self.a, choice)
        self.assertEqual(receipt["结果"], "主动行动未配对")
        self.assertNotIn("已引荐", receipt)

    def test_elimination_closes_incoming_and_accepted_without_payment(self):
        self.invite(sender=2, receiver=0)
        self.invite(mutual=True)
        self.a["alive"] = False
        before = list(self.a["notices39"])
        invite39.clean(self.w)
        invite39.schedule(self.w, self.people, 1080)
        self.assertFalse(self.w["invites39"])
        self.assertEqual(self.events().count("cancelled"), 2)
        self.assertEqual(self.a["notices39"], before)
        self.assertFalse(self.w["ledger"])
        self.assertTrue(all(p["meet"] is None for p in self.people))

    def test_large_contact_list_protects_identity_and_never_expands_gifts(self):
        self.a["contacts39"] = {str(i): 1 for i in range(1, 16)}
        self.people[13]["alive"] = False
        self.people[14]["age"] = 17
        self.people[15]["away"] = True
        for p, q in ((self.a, self.people[12]), (self.people[12], self.a)):
            engine.link(p, q).update(count=1, friend=True)
        peers, menu = [], {}
        invite39.extend_menu(self.w, self.a, peers, menu)
        self.assertEqual([p["id"] for p in peers], list(range(1, 13)))
        self.assertTrue(set(menu) >= {"date11", "meet11"})
        self.assertFalse(any(key.startswith(("give", "refer", "home")) for key in menu))
        answer, row = self.decide(0, menu, {"action": "约会"}, {"to": 12})
        self.assertEqual(answer["pick"], "date11")
        event = {"pick": "date11", "peers": [[p["id"]] for p in peers]}
        self.assertEqual(identity32.verify_peer(self.w, event, row, answer), 12)
