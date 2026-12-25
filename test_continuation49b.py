"""Regressions for the one newly allowed stop condition, without any provider or run data."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from test_reply39 import social_window
from town import admit21, decision31, launch28, launch41, meter21, reply39, server
from town.v49b import invitations


class InvitationContinuation(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.key = "210801/2/26/social"
        self.plan = admit21.plan21()
        self.model = next(r["model"] for r in self.plan["models"] if "llama" in r["model"])
        spec = {
            "models": self.plan["models"],
            "assignments": {"210801": [self.model] * 100},
            "combinedLimit": 800,
            "exchange": self.plan["exchange_assumption"],
            "previousSpend": {},
        }
        self.journal = meter21.Journal(folder / "study.sqlite", spec)
        self.addCleanup(self.journal.db.close)
        self.enterContext(invitations.protocol(folder, spec))

    def decide(self, responses):
        stream = iter(responses)

        def simulate(route, body):
            call = launch41.offline_reply(route, {"messages": [{}, {"content": ""}]})
            call.update(refusal=False, redacted=False)
            if "待回应邀约" in body["messages"][1]["content"]:
                call.update(next(stream))
            return call

        meter = launch28.ReliableMeter(self.journal, self.plan, 800, simulate, offline=True)
        view = social_window(2)
        context = SimpleNamespace(key=self.key, validation=(view, None, None))
        session = SimpleNamespace(
            context=context, settling=False, send=meter, allow_format_miss=True
        )
        raw = decision31.Session.request(session, self.model, view.messages, None)
        return dict(
            context.validation_result,
            key=self.key,
            route=self.model,
            messages=view.messages,
            mapping=view.mapping,
            attempts=[{"raw": raw}],
            result=["pass", ""],
        )

    def test_truncated_page_is_not_consent_and_replay_rechecks_ledger(self):
        row = self.decide([{"finish": "length", "raw": '{"0":"接受"}'}] + [{"raw": '{"7":1}'}] * 7)
        self.assertTrue(reply39.missed(row))
        self.assertEqual(reply39.decisions(row), {})
        self.assertIsNone(row["phases31"][0]["raw"])
        self.assertEqual(row["phases31"][-1]["phase"], "action")
        decision31.replay(row)
        db = self.journal.db
        key = self.key + "/reply/1"
        blob, fee = db.execute("SELECT reply,fee FROM calls WHERE k=?", (key,)).fetchone()
        call = server.unpack(blob)
        for replacement, price in (
            (None, fee),
            (server.pack(dict(call, refusal=True)), fee),
            (server.pack(dict(call, finish="unknown")), fee),
            (blob, fee + 1),
        ):
            with db:
                db.execute("UPDATE calls SET reply=?,fee=? WHERE k=?", (replacement, price, key))
            with self.assertRaises(ValueError):
                decision31.replay(row)

    def test_final_valid_response_still_wins(self):
        row = self.decide([{"finish": "length"}] * 7 + [{"raw": '{"1":"婉拒"}'}])
        self.assertFalse(reply39.missed(row))
        self.assertEqual(reply39.decisions(row), {0: "暂缓", 1: "婉拒"})
        decision31.replay(row)

    def test_refusal_cannot_become_a_technical_miss(self):
        with self.assertRaisesRegex(ValueError, "拒答"):
            self.decide([{"refusal": True}] + [{"raw": "bad"}] * 7)

    def test_no_complete_text_still_stops(self):
        with self.assertRaisesRegex(ValueError, "未取得完整"):
            self.decide([{"finish": "length"}] * 8)
