"""Replay model-selected labels and check delivery without a provider or run files."""

import json
import sqlite3
import unittest
from contextlib import closing
from copy import deepcopy

from town import (
    audit30,
    choice31,
    cognition17,
    decision31,
    policy,
    server,
    social30,
    traffic37,
)


def expression(day=1, recipients=(2, 1, 3)):
    people = [
        {
            "name": name,
            "id": index,
            "age": 20,
            "alive": True,
            "born": -7200,
            "cash": 10,
            "start": 10,
            "balance": [],
            "minutes": {"休闲": 1440},
            "meals": 2,
            "paid": 0,
            "meet": None,
        }
        for index, name in enumerate(("甲", "乙", "丙", "丁", "戊"))
    ]
    names = [social30.label(person) for person in people[1:]]
    obs = {
        "提示": "",
        "简化社交": True,
        "来信": [],
        "本人最近发出": [],
        "可选顶层字段及合法值": {"to": names, "to2": names, "to3": names},
        "选项": [
            {"编号": "123", "行动": "日常互动"},
            {"编号": "456", "行动": "本次不参与"},
        ],
    }
    messages = [
        {"role": "system", "content": ""},
        {"role": "user", "content": policy.encode(obs)},
    ]
    mapping = {"123": "mail", "456": "pass"}
    view = cognition17.Presentation(messages, mapping, None, policy.UNLIMITED)
    replies = iter(
        [{"action": "日常互动"}, {"to": recipients, "act": "问候", "mood": "开心"}]
    )
    raw, phases = choice31.decide(view, lambda *_: policy.encode(next(replies)))
    answer = json.loads(view.decode(raw))
    body = answer.pop("message")
    pick = answer.pop("pick")
    choice = {
        "kind": "choice",
        "slot": "social",
        "actor": 0,
        "pick": pick,
        "extras": answer,
    }
    world = {
        "seed": 123,
        "day": day,
        "cfg": {"social30": True, "simple38": True},
        "people": people,
        "evidence": [choice],
    }
    social30.direct(world, people[0], pick, body, choice)
    receipt = {"日": day, **choice["directReceipt"], "通信": choice["通信"]}
    people[0]["lastSettlement"] = {"social": receipt.copy()}
    row = {
        "messages": messages,
        "mapping": mapping,
        "route": "模型甲",
        "status": "valid",
        "result": [pick, body],
        "phases31": phases,
        "attempts": [{"raw": raw}],
        "receipt": receipt,
    }
    return world, {f"123/{day}/0/social": row}


class MultiRecipient(unittest.TestCase):
    def test_one_choice_accounts_for_each_authorized_recipient(self):
        world, log = expression()
        decision31.verify_day(world, log)
        counts, findings = audit30.check_day(world, log)
        self.assertFalse(findings)
        self.assertEqual(counts["送达"], 3)
        self.assertEqual(counts["多人表达窗口"], 1)
        self.assertEqual(counts["有正文"], 0)

    def test_missing_extra_duplicate_unselected_or_changed_envelopes(self):
        world, log = expression()
        for change in (
            lambda rows: rows.pop(),
            lambda rows: rows.append(rows[1].copy()),
            lambda rows: rows[1].update(peer=1),
            lambda rows: rows[1].update(peer=4),
            lambda rows: rows[1].update(text="感谢"),
            lambda rows: rows[2].update(action="askFood"),
            lambda rows: rows[3].update(actor=4),
            lambda rows: rows[0]["extras"].update(to3="乙#1"),
        ):
            altered = deepcopy(world)
            change(altered["evidence"])
            with self.assertRaises(ValueError):
                decision31.verify_day(altered, log)
            self.assertTrue(audit30.check_day(altered, log)[1])

    def test_deceased_sender_and_each_recipient_are_ineligible(self):
        for index in (0, 1, 2, 3):
            world, log = expression()
            world["people"][index]["alive"] = False
            with self.assertRaisesRegex(ValueError, "淘汰"):
                decision31.verify_day(world, log)
            self.assertTrue(audit30.check_day(world, log)[1])

    def test_receipt_must_match_authorization_even_if_saved_in_memory(self):
        for edit in (
            {"表达": "感谢"},
            {"对象": "乙#1"},
            {"收件人": ["丙#2", "乙#1", "戊#4"]},
        ):
            world, log = expression()
            log["123/1/0/social"]["receipt"].update(edit)
            world["people"][0]["lastSettlement"]["social"].update(edit)
            world["evidence"][0]["directReceipt"].update(edit)
            with self.assertRaisesRegex(ValueError, "回执"):
                decision31.verify_day(world, log)
            self.assertTrue(audit30.check_day(world, log)[1])

    def test_repeated_label_has_its_own_counts_per_recipient(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(
                "CREATE TABLE frames(id,day,model); CREATE TABLE decisions(id,day,log);"
            )
            for day, names in [(1, (2, 1, 3)), (2, (1, 4)), (3, (1,))]:
                world, log = expression(day, names)
                db.execute(
                    "INSERT INTO frames VALUES(1,?,?)", (day, server.pack(world))
                )
                db.execute(
                    "INSERT INTO decisions VALUES(1,?,?)", (day, server.pack(log))
                )
            result = traffic37.report(db)
            self.assertEqual(
                traffic37.report(db, start=3)["total"]["labelRepeatsAfterFirst"], 0
            )
        total = result["total"]
        self.assertEqual(total["socialWindows"], 3)
        self.assertEqual(total["multiRecipientWindows"], 2)
        self.assertEqual(total["delivered"], 6)
        self.assertEqual(total["deliveredWithLabel"], 6)
        self.assertEqual(total["labelRepeatsAfterFirst"], 2)
        self.assertEqual(total["deliveredWithText"], 0)
        self.assertEqual(total["repeatsAfterFirst"], 0)
        self.assertEqual(result["top"], [])
