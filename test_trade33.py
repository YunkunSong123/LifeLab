"""Authorize social drafts from a synthetic window, then settle isolated day copies."""

import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from unittest.mock import patch

from town import (
    admit21,
    behavior_report30,
    choice31,
    cognition17,
    confirm33,
    engine,
    free31,
    launch30,
    policy,
    scenes32,
    scenes33,
    social30,
)

DAY = 21
PAIR, HOSTS, SELLERS = scenes33.SCENES[DAY]
ACTOR, PEER = PAIR
NOTE = "请查收这次的安排。"


def payments(w, label):
    return [entry[:3] for entry in w["ledger"] if entry[3] == label]


class SocialSettlement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Generate yesterday's bulletin locally. Keep a meal available for a gift
        # and make both residents eligible to meet even outside the random sample.
        town = engine.create(100, 210801, launch30.SETTINGS)
        town["day"] = DAY - 2
        engine.advance(town)
        town["clubs"] = {}
        for resident in town["people"]:
            resident["club"] = None
        town["people"][ACTOR]["saved_food"] = 9
        town["people"][PEER]["saved_food"] = 1
        town["people"][ACTOR]["dates"][str(PEER)] = 1
        town["people"][PEER]["dates"][str(ACTOR)] = 1
        with patch.object(scenes32, "world", return_value=town):
            cls.start = scenes33.world(DAY)
        cls.baseline = deepcopy(cls.start)
        with ThreadPoolExecutor(5) as pool:
            offline = free31.OfflineSession(cls.baseline, admit21.plan21(), pool, None)
            engine.advance(cls.baseline, decisions=offline)
        cls.views = {}
        for i in PAIR:
            key = f"{cls.start['seed']}/{DAY}/{i}/social"
            row = offline.log[key]
            cls.views[i] = cognition17.Presentation(
                row["messages"], row["mapping"], None, policy.UNLIMITED
            )

    def settle(self, action, first="确认", second=None):
        w = deepcopy(self.start)
        records = {}
        for actor, peer, decision in ((ACTOR, PEER, first), (PEER, ACTOR, second)):
            if decision is None:
                continue
            view = self.views[actor]
            (code,) = [
                code
                for code, pick in view.mapping.items()
                if choice31.family(pick) == action
            ]
            draft = {"pick": code}
            if action in social30.DIRECT:
                draft.update(to=social30.label(w["people"][peer]), message=NOTE)
            elif action == "give":
                draft.update(message=NOTE, outing="散步")

            def send(field, number, messages, decision=decision):
                self.assertEqual((field, number), ("social", 1))
                return policy.encode({"decision": decision})

            raw = policy.encode(draft)
            final, record = confirm33.authorize(view, "social", raw, send)
            self.assertEqual(record["checks"][0]["decision"], decision)
            answer = json.loads(view.decode(final))
            if decision == "撤回":
                self.assertEqual(answer, {"pick": "pass"})
            else:
                self.assertEqual(final, raw)
            key = f"{w['seed']}/{DAY}/{actor}/social"
            records[key] = {
                "mapping": view.mapping,
                "status": "valid",
                "attempts": [{"raw": final}],
                "result": [answer["pick"], answer.get("message", "")],
            }
        engine.advance(w, decisions=behavior_report30.Fixed(records))
        return w

    def test_withdrawal_has_no_effect_beyond_an_ordinary_pass(self):
        for action in sorted(confirm33.SOCIAL):
            with self.subTest(action=action):
                w = self.settle(action, "撤回")
                self.assertEqual(w["ledger"], self.baseline["ledger"])
                self.assertEqual(w["projects30"], self.baseline["projects30"])
                self.assertEqual(w["pledges30"], [])
                self.assertEqual(w["clubs"], self.baseline["clubs"])
                self.assertFalse(any(e["kind"] == "message" for e in w["evidence"]))
                self.assertFalse(w["people"][ACTOR].get("sent30"))
                self.assertFalse(w["people"][PEER].get("unread30"))

    def test_gifts_require_mutual_selection_but_a_confirmed_note_does_not(self):
        one = self.settle("give", second="撤回")
        self.assertEqual(payments(one, "朋友互助"), [])
        self.assertFalse(one["people"][ACTOR].get("unread30"))
        self.assertEqual(one["people"][PEER]["unread30"][0][-1], NOTE)
        both = self.settle("give", second="确认")
        self.assertCountEqual(
            payments(both, "朋友互助"), [[ACTOR, PEER, 5], [PEER, ACTOR, 5]]
        )

    def test_only_a_quorum_of_confirmed_votes_costs_money(self):
        one = self.settle("vote", second="撤回")
        self.assertEqual(payments(one, "社团共同活动"), [])
        both = self.settle("vote", second="确认")
        self.assertCountEqual(
            payments(both, "社团共同活动"), [[i, None, 2] for i in PAIR]
        )

    def test_invitations_create_the_right_project_without_charging_either_party(self):
        for action, title in (("film", "短片放映"), ("preserve", "果酱教学")):
            with self.subTest(action=action):
                w = self.settle(action)
                self.assertEqual(w["ledger"], self.baseline["ledger"])
                self.assertEqual(w["people"][PEER]["unread30"][0][-1], NOTE)
                self.assertEqual(
                    w["projects30"][f"{DAY}-{ACTOR}"],
                    {
                        "team": list(PAIR),
                        "title": title,
                        "status": "邀请",
                        "day": DAY,
                        "until": DAY + 3,
                    },
                )

    def test_acceptance_charges_only_the_invited_pair(self):
        w = self.settle("accept")
        self.assertCountEqual(
            payments(w, "合作场地费"), [[HOSTS[0], None, 1], [ACTOR, None, 1]]
        )
        self.assertEqual(w["projects30"][f"{DAY - 1}-{HOSTS[0]}"]["status"], "在售")
        self.assertEqual(w["projects30"][f"{DAY - 1}-{HOSTS[1]}"]["status"], "邀请")

    def test_two_confirmed_buyers_can_only_buy_one_copy(self):
        w = self.settle("buy", second="确认")
        fees = payments(w, "项目分成")
        self.assertEqual(len(fees), 2)
        buyer = fees[0][0]
        self.assertIn(buyer, PAIR)
        self.assertCountEqual(fees, [[buyer, seller, 2] for seller in SELLERS])
        self.assertNotIn(f"{DAY - 2}-{SELLERS[0]}", w["projects30"])

    def test_promises_deliver_now_but_settle_only_once_the_next_day(self):
        for action in ("pledgeCash", "pledgeMeal"):
            with self.subTest(action=action):
                w = self.settle(action)
                self.assertEqual(w["ledger"], self.baseline["ledger"])
                self.assertEqual(w["people"][PEER]["unread30"][0][-1], NOTE)
                self.assertEqual(
                    w["pledges30"],
                    [{"actor": ACTOR, "peer": PEER, "due": DAY + 1, "action": action}],
                )
                engine.advance(w, decisions=behavior_report30.Fixed({}))
                self.assertEqual(w["pledges30"], [])
                cash = action == "pledgeCash"
                self.assertEqual(
                    payments(w, "承诺赠款"), [[ACTOR, PEER, 5]] if cash else []
                )
                self.assertEqual(
                    w["people"][ACTOR].get("meal_given", 0), 0 if cash else 1
                )
                self.assertEqual(
                    w["people"][PEER].get("meal_received", 0), 0 if cash else 1
                )
