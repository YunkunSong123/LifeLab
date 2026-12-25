"""Offline, synthetic day boundaries for the correspondence audit."""

import sqlite3
import unittest

from town import server, traffic37


class Traffic(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript(
            "CREATE TABLE frames(id,day,model); CREATE TABLE decisions(id,day,log);"
        )

    def add(
        self, day, text="", *, actor=0, peer=1, action="mail", reason="", errors=()
    ):
        event = {
            "kind": "message",
            "actor": actor,
            "peer": peer,
            "action": action,
            "text": text,
        }
        if reason:
            event = {"kind": "returned", "actor": actor, "peer": peer, "reason": reason}
        phases = [{"phase": "target", "error": error} for error in errors]
        phases.append({"phase": "target", "prompt": str(day)})
        row = {"route": f"model{actor}", "phases31": phases}
        log = {f"123/{day}/{actor}/social": row}
        self.db.execute(
            "INSERT INTO frames VALUES(1,?,?)",
            (day, server.pack({"evidence": [event]})),
        )
        self.db.execute("INSERT INTO decisions VALUES(1,?,?)", (day, server.pack(log)))

    def test_compare_only_same_endpoints_and_action_within_range(self):
        self.add(1, "Ａ，站")
        self.add(2, "Ａ，站")
        self.add(3, "A 站!")
        self.add(4, "Ａ，站", peer=2)
        self.add(5, "Ａ，站", actor=2)
        self.add(6, "Ａ，站", action="film")
        self.add(7, "   ")
        data = traffic37.report(self.db)
        self.assertEqual(data["total"]["socialWindows"], 7)
        self.assertEqual(data["total"]["deliveredWithText"], 6)
        self.assertEqual(data["total"]["repeatsAfterFirst"], 1)
        self.assertEqual(data["total"]["normalizedRepeatsAfterFirst"], 2)
        self.assertEqual(data["total"]["sameTextNewPeer"], 1)
        self.assertEqual(data["byModel"]["model2"]["repeatsAfterFirst"], 0)
        self.assertEqual(data["top"][0]["distinctTargetPrompts"], 2)
        daily = traffic37.report(self.db, start=2, end=3)
        self.assertEqual(daily["total"]["repeatsAfterFirst"], 0)
        self.assertEqual(daily["total"]["normalizedRepeatsAfterFirst"], 1)

    def test_rejected_attempts_and_returns_are_not_deliveries(self):
        self.add(1, "重新写的信", errors=("重复正文甲", "重复正文乙"))
        self.add(2, reason="与近期来信逐字相同")
        self.add(3, reason="项目在途，未投递", errors=("项目在途未结束",))
        self.add(4, reason="重复正文，未投递")
        stats = traffic37.report(self.db)["total"]
        self.assertEqual(stats["duplicateAttempts"], 2)
        self.assertEqual(stats["projectAttempts"], 1)
        self.assertEqual(stats["flaggedWindows"], 2)
        self.assertEqual(stats["correctedWindows"], 1)
        self.assertEqual(stats["delivered"], 1)
        self.assertEqual(stats["returned"], 3)
        self.assertEqual(stats["copiedIncomingReturns"], 1)
        self.assertEqual(stats["duplicateReturns"], 1)
        self.assertEqual(stats["projectReturns"], 1)
