"""Behavior at the refusal boundary, with no provider or live journal."""

import json
import unittest
from types import SimpleNamespace

from town import engine, invite39, probes21, social30, social42


class RefusalTests(unittest.TestCase):
    def setUp(self):
        self.w = engine.create(
            16,
            42,
            {"social30": True, "simple38": True, "invite39": True, "balance42": True},
        )
        self.w.update(day=1, evidence=[], invites39=[])
        self.a, self.b, self.c = self.w["people"][:3]
        for person in (self.a, self.b, self.c):
            person.update(
                busy=1080,
                bedtime=1380,
                sick=False,
                care=0,
                care_left=0,
                impulse=0,
                meet=None,
                hours=0,
                staff=[],
                energy=70,
            )
        for other in (self.b, self.c):
            engine.link(self.a, other).update(count=1)
            engine.link(other, self.a).update(count=1)

    def menu(self, p, q):
        menu = {"meet0": "见面", "friend0": "提议交友"}
        social30.menu_for(self.w, p, menu)
        invite39.extend_menu(self.w, p, [q], menu)
        return menu

    def propose(self, actor=0, peer=1, action="friend"):
        proposals = {actor: (action + "0", "", [], {"extras": {}})}
        matches = {actor: (peer, action, "")}
        invite39.issue(self.w, proposals, matches, 1080)

    def reply(self, word):
        self.w["day"] += 1
        (item,) = self.w["invites39"]
        actor, peer = item["actor"], item["peer"]
        obs = {"提示": ""}
        invite39.present(self.w, self.w["people"][peer], obs)
        row = {
            "messages": [{}, {"content": json.dumps(obs)}],
            "phases31": [{"phase": "reply", "raw": json.dumps({str(actor): word})}],
        }
        session = SimpleNamespace(
            log={f"42/{self.w['day']}/{peer}/social": row}, routes=[None] * 16
        )
        invite39.process_replies(self.w, {peer: ("pass", "", [], {})}, session)

    def test_directed_same_kind_lock_survives_reload_and_expires(self):
        self.propose()
        self.reply("婉拒")
        self.w = json.loads(json.dumps(self.w))
        self.a, self.b, self.c = self.w["people"][:3]
        for gap in range(8):
            self.w["day"] = 2 + gap
            menu = self.menu(self.a, self.b)
            self.assertNotIn("friend0", menu)
            self.assertIn("meet0", menu)
            self.assertIn("mail", menu)
            self.assertIn("friend0", self.menu(self.b, self.a))
            self.assertIn("friend0", self.menu(self.a, self.c))
        with self.assertRaisesRegex(ValueError, "婉拒"):
            self.propose()
        self.w["day"] += 1
        self.assertIn("friend0", self.menu(self.a, self.b))
        self.assertNotIn("declines42", self.a)

    def test_defer_expire_and_cancel_do_not_count_as_declining(self):
        self.propose()
        self.reply("暂缓")
        self.assertNotIn("friend0", self.menu(self.a, self.b))
        self.assertNotIn("declines42", self.a)
        self.w["day"] += 1
        invite39.clean(self.w, closing=True)
        self.assertIn("friend0", self.menu(self.a, self.b))
        self.propose()
        key = self.w["invites39"][0]["id"]
        invite39.process_replies(self.w, {0: ("withdraw:" + key, "", [], {})}, None)
        self.assertIn("friend0", self.menu(self.a, self.b))

    def test_reverse_acceptance_restores_contact_and_appointment(self):
        self.propose(action="meet")
        self.reply("婉拒")
        self.assertNotIn("meet0", self.menu(self.a, self.b))
        self.propose(1, 0, "meet")
        self.reply("接受")
        self.assertFalse(social42.cooling(self.w, self.a, 1, "meet"))
        self.assertEqual(self.w["invites39"][0]["status"], "accepted")
        invite39.schedule(self.w, [self.a, self.b], 1080)
        self.assertEqual((self.a["meet"], self.b["meet"]), (1, 0))
        self.assertFalse(self.w["invites39"])

    def test_meet_permitted_again_next_day(self):
        self.propose(action="meet")
        self.reply("婉拒")
        self.assertNotIn("meet0", self.menu(self.a, self.b))
        self.w["day"] += 1
        self.assertIn("meet0", self.menu(self.a, self.b))

    def test_date_refusal_does_not_end_friendship_or_block_messages(self):
        engine.link(self.a, self.b)["friend"] = True
        engine.link(self.b, self.a)["friend"] = True
        self.propose(action="date")
        self.reply("婉拒")
        menu = self.menu(self.a, self.b)
        self.assertNotIn("date0", menu)
        self.assertIn("meet0", menu)
        self.assertIn("date0", self.menu(self.b, self.a))
        self.assertIn(1, engine.friends(self.w, self.a))
        self.assertIn("mail", menu)
        self.w["day"] += 7
        self.assertNotIn("date0", self.menu(self.a, self.b))
        self.w["day"] += 1
        self.assertIn("date0", self.menu(self.a, self.b))

    def test_unmodified_protocol_preserves_original_menu(self):
        del self.w["cfg"]["balance42"]
        self.propose()
        self.reply("婉拒")
        self.assertNotIn("declines42", self.a)
        self.assertIn("friend0", self.menu(self.a, self.b))


class SurveyPromptTests(unittest.TestCase):
    def sample(self, enabled, day=180):
        w = engine.create(16, 42, {"balance42": enabled})
        w["day"] = day
        w["people"][1]["alive"] = False
        calls = {}

        def offline(key, model, messages):
            self.assertNotIn(key, calls)
            calls[key] = messages
            if key.endswith("满意度"):
                return '{"满意度":7}'
            return "{}"

        saved = probes21.collect(w, ["model"] * 2, SimpleNamespace(map=map), offline)
        self.assertEqual(list(saved), ["0"])
        self.assertEqual(len(calls), len(saved["0"]))
        return saved["0"], calls

    def test_only_format_changes_skips_and_invalids_never_trigger_resubmission(self):
        original, before = self.sample(False)
        changed, after = self.sample(True)
        self.assertEqual(list(before), list(after))
        self.assertEqual(len(changed), 15)
        for old, new in zip(original, changed, strict=True):
            expected = "无效" if new["kind"] == "满意度" else "跳过"
            self.assertEqual((new["status"], old["status"]), (expected, expected))
            self.assertIsNone(new["value"])
            prompt = new["messages"][1]["content"]
            self.assertNotEqual(prompt, old["messages"][1]["content"])
            self.assertIn("空对象{}", prompt)
            self.assertNotIn("可附理由字段", prompt)
            if new["kind"].startswith("配对"):
                self.assertIn("键名“接受”", prompt)
                self.assertIn("键名“理由”", prompt)
            elif new["kind"] == "满意度":
                self.assertIn("键名“satisfaction”", prompt)
            elif new["kind"].startswith(("情境", "自评")):
                self.assertIn("键名“profile”", prompt)
            else:
                self.assertIn("键名“回答”", prompt)

    def test_arrival_question_stays_optional(self):
        changed, _ = self.sample(True, day=0)
        self.assertEqual(len(changed), 1)
        self.assertEqual(changed[0]["status"], "跳过")
        self.assertIn("键名“回答”", changed[0]["messages"][1]["content"])
