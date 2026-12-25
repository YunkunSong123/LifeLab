"""0.33 invitation reporting uses only completed days from the selected world."""

import json
import sqlite3
import unittest

from town import contact39, engine, monitor22, server


def event(key, action, outcome):
    return {"kind": "invite39", "id": key, "action": action, "event": outcome}


class InvitationReportingTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript(
            "CREATE TABLE meta(spec); CREATE TABLE calls(k,elapsed,fee);"
            "CREATE TABLE frames(id,day,model,stats); CREATE TABLE decisions(id,day,log)"
        )

    def save(self, arm, day, events, outstanding=()):
        world = engine.create(5, 39, {})
        world.update(day=day, evidence=events, invites39=outstanding)
        self.db.execute(
            "INSERT INTO frames VALUES(?,?,?,?)",
            (arm, day, server.pack(world), json.dumps({"gini": 0.0})),
        )
        self.db.execute(
            "INSERT INTO decisions VALUES(?,?,?)", (arm, day, server.pack({}))
        )

    def test_monitor_limits_daily_view_to_new_stages_and_selected_day(self):
        self.save(1, 1, [event("1-2", "meet", "sent")])
        self.save(
            1,
            2,
            [
                event("1-2", "meet", "accepted"),
                event("1-2", "meet", "met"),
                {"kind": "meeting", "actions": ["meet", "meet"]},
                {"kind": "meeting", "actions": ["give", "meet"]},
                {"kind": "message", "action": "mail"},
                event("2-1", "friend", "mutual"),
                event("2-1", "friend", "friends"),
            ],
        )
        for stage in ("formal32", "probe39", "probe39b", "formal33"):
            with self.subTest(stage=stage):
                self.assertIn(stage, monitor22.EXTRA_STAGES)
                spec = {
                    "stage": stage,
                    "days": 3,
                    "models": [{"model": "model", "label": "m"}],
                    "assignments": {"39": ["model"] * 5},
                }
                self.db.execute(
                    "INSERT OR REPLACE INTO meta(rowid,spec) VALUES(1,?)",
                    (json.dumps(spec),),
                )
                latest = monitor22.snapshot(self.db)
                self.assertIn("runStatus", latest)
                if stage == "formal32":
                    self.assertNotIn("invitations", latest)
                    continue
                stats = latest["invitations"]
                self.assertEqual(stats["sent"], 0)
                self.assertEqual(stats["meetings"], 2)
                for key in ("accepted", "responded", "met", "mutual", "friends"):
                    self.assertEqual(stats[key], 1)
                first = monitor22.snapshot(self.db, day=1)["invitations"]
                self.assertEqual((first["sent"], first["met"]), (1, 0))

    def test_replies_and_end_of_period_inventory(self):
        defer = event("1-0", "date", "deferred")
        self.save(
            1,
            2,
            [defer, defer, event("1-4", "meet", "declined")],
            [{"action": "date", "status": "pending"}],
        )
        self.save(
            1,
            3,
            [
                defer,
                event("1-0", "date", "expired"),
                event("2-1", "meet", "accepted"),
                event("1-2", "meet", "unscheduled"),
                event("1-3", "friend", "cancelled"),
            ],
            [{"action": "meet", "status": "accepted"}],
        )
        self.save(2, 2, [event("1-2", "meet", "accepted")])
        self.db.execute("PRAGMA query_only=ON")
        result = contact39.report(self.db)
        self.assertEqual(result["days"], [2, 3])
        self.assertEqual(result["byAction"]["date"]["responded"], 1)
        stats = result["total"]
        self.assertEqual(stats["deferred"], 2)
        self.assertEqual(stats["responded"], 3)
        self.assertEqual(stats["pendingAtEnd"], 0)
        for key in (
            "acceptedAtEnd",
            "accepted",
            "declined",
            "cancelled",
            "expired",
            "unscheduled",
        ):
            self.assertEqual(stats[key], 1)
        early = contact39.report(self.db, end=2)["total"]
        self.assertEqual((early["pendingAtEnd"], early["acceptedAtEnd"]), (1, 0))
        self.assertEqual(contact39.report(self.db, start=3)["total"]["declined"], 0)
        with self.assertRaises(ValueError):
            contact39.report(self.db, start=3, end=2)
