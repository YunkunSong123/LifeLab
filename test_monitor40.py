"""Daily training and leisure reporting reads only the selected settled day."""

import json
import sqlite3
import unittest

from town import contact39, engine, monitor22, server


class DailyMonitorTests(unittest.TestCase):
    def test_new_stages_keep_invitations_and_isolate_personal_choices(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript(
            "CREATE TABLE meta(spec); CREATE TABLE calls(k,elapsed,fee);"
            "CREATE TABLE frames(id,day,model,stats); CREATE TABLE decisions(id,day,log)"
        )
        for stage in ("probe40", "probe40b", "formal34", "formal33"):
            self.assertIn(stage, contact39.STAGES)
            self.assertIn(stage, monitor22.EXTRA_STAGES)
            spec = {
                "stage": stage,
                "days": 3,
                "models": [{"model": "model", "label": "m"}],
                "assignments": {"40": ["model"] * 5},
            }
            db.execute(
                "INSERT OR REPLACE INTO meta(rowid,spec) VALUES(1,?)",
                (json.dumps(spec),),
            )
            world = engine.create(5, 40, {"daily40": stage != "formal33"})
            world["evidence"] = []
            person = world["people"][0]
            for day in (0, 1):
                world["day"] = day
                if day:
                    person["leisure40"] = {
                        "slot": "market",
                        "choice": "自学",
                        "start": 1260,
                        "minutes": 30,
                    }
                    world["people"][1]["leisure40"] = {
                        "slot": "work",
                        "choice": "散步",
                        "start": None,
                        "minutes": 0,
                    }
                    world["people"][2]["leisure40"] = {
                        "slot": "work",
                        "choice": None,
                        "start": None,
                        "minutes": 0,
                    }
                db.execute(
                    "INSERT OR REPLACE INTO frames(rowid,id,day,model,stats) VALUES(?,1,?,?,?)",
                    (day + 1, day, server.pack(world), '{"gini":0}'),
                )
                db.execute(
                    "INSERT OR REPLACE INTO decisions(rowid,id,day,log) VALUES(?,1,?,?)",
                    (day + 1, day, server.pack({})),
                )
            snap = monitor22.snapshot(db)
            self.assertIn("invitations", snap)
            self.assertIn("runStatus", snap)
            if stage == "formal33":
                self.assertNotIn("dailyLife", snap)
                self.assertNotIn("自选休闲", snap["person"])
                continue
            summary = snap["dailyLife"]
            self.assertEqual(summary["可选休闲"], 3)
            self.assertEqual(summary["指定休闲"], 2)
            self.assertEqual(summary["实际参加"], 1)
            self.assertEqual(summary["自选休闲总分钟"], 30)
            self.assertEqual(snap["person"]["自选休闲"], "自学")
            self.assertEqual(monitor22.snapshot(db, day=0)["dailyLife"]["可选休闲"], 0)

    def test_graduates_and_tickets_reconcile_by_person(self):
        w = engine.create(5, 40, {"daily40": True})
        w["day"] = 10
        today, waiting, first, prior, studying = w["people"]
        for p in w["people"]:
            p.update(displaced=1, training=3, last_class=6, returned=None)
        today["last_class"] = 10
        first["returned"] = 10
        prior["returned"] = 9
        studying.update(training=2, last_class=10)
        first["plan"] = [[1200, 1260, "演出", 2, "休闲"]]
        w["ledger"] = [[waiting["id"], 4, 5, "演出"]]
        log = {f"40/10/{first['id']}/work": {}}
        stats = monitor22.daily_life(w, engine.stats(w), log)
        self.assertEqual(stats["当日参训"], 2)
        self.assertEqual(stats["已结业"], 4)
        self.assertEqual(stats["结业待复工"], 2)
        self.assertEqual(stats["当日获工作选项"], "1 / 2")
        self.assertEqual(stats["当日首次复工"], 1)
        self.assertEqual(stats["已首次复工"], 2)
        self.assertEqual(stats["演出购票"], 1)
        self.assertEqual(stats["完整观看"], 1)
        self.assertEqual(stats["票与观看不符"], 2)
        w["ledger"][0][0] = first["id"]
        self.assertEqual(
            monitor22.daily_life(w, engine.stats(w), log)["票与观看不符"], 0
        )
        self.assertEqual(monitor22.personal_day(first)["观看演出分钟"], 60)
        self.assertEqual(monitor22.personal_day(first)["首次复工"], "第 10 天")
