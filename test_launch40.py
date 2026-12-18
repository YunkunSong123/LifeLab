"""Offline checks for the frozen 0.33 ledger and independently billed 0.34 trial."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from town import admit21, launch21, launch29, launch39, launch40, policy


class Launch40Test(unittest.TestCase):
    def setUp(self):
        self.plan = admit21.plan21()
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        base = Path(tmp)
        self.first = base / "probe40"
        self.retry = base / "probe40b"
        self.enterContext(
            patch.multiple(
                launch40,
                TRIAL=self.first,
                RETRY=self.retry,
                FOLDER=base / "formal34",
            )
        )
        if not (launch39.FOLDER / "study.sqlite").exists():
            self.enterContext(
                patch.object(
                    launch40,
                    "control",
                    side_effect=lambda: (
                        launch29.read(launch39.REGISTRATION),
                        22.06684008,
                    ),
                )
            )

    def journal(self, folder, trial, day, fees):
        folder.mkdir()
        raw = json.dumps(trial)
        (folder / "manifest.json").write_text(raw, encoding="utf8")
        with closing(sqlite3.connect(folder / "study.sqlite")) as db, db:
            db.execute("CREATE TABLE meta(spec)")
            db.execute("INSERT INTO meta VALUES(?)", (raw,))
            db.execute("CREATE TABLE frames(id,day)")
            db.execute("INSERT INTO frames VALUES(1,?)", (day,))
            db.execute("CREATE TABLE calls(k,reply,fee)")
            db.executemany("INSERT INTO calls VALUES(?,?,?)", fees)

    def test_control_cost_protocol_and_isolation(self):
        frozen = launch29.read(launch39.REGISTRATION)
        spec = launch40.candidate(self.plan, self.first)
        self.assertEqual(spec["stage"], "formal34")
        self.assertEqual(spec["settings"], {**frozen["settings"], "daily40": True})
        for field in (
            "models",
            "assignments",
            "exchange",
            "days",
            "endpoints",
            "correspondence",
        ):
            self.assertEqual(spec[field], frozen[field])
        protocol = spec["decisionProtocol"].copy()
        self.assertEqual(protocol.pop("daily40")["performance"]["duration"], 60)
        self.assertEqual(protocol, frozen["decisionProtocol"])
        self.assertNotIn("validatedBy", spec)
        self.assertEqual(
            spec["previousSpend"], {**frozen["previousSpend"], "formal33": 22.06684008}
        )
        self.assertEqual(launch40.budget(spec), 687.002546096)
        self.assertEqual(
            set(spec["source"]), set(frozen["source"]) | set(launch40.NEW_SOURCES)
        )
        trial = launch40.trial_spec(spec, self.first)
        self.assertEqual((trial["seed"], trial["start"], trial["days"]), (210801, 0, 3))
        self.assertEqual(launch40.budget(trial), 3)
        self.assertEqual(launch21.STAGES["formal"], ([210801, 210802], 1080))

    def test_retry_counts_unsettled_receipts_and_verifies_archive(self):
        base = launch40.candidate(self.plan, self.first)
        self.journal(
            self.first,
            launch40.trial_spec(base, self.first),
            1,
            [
                ("210801/1/1/work/1", b"receipt", 0.1),
                ("210801/2/2/work/1", b"receipt", 0.2),
            ],
        )
        with self.assertRaisesRegex(ValueError, "未暂停"):
            launch40.candidate(self.plan, self.retry)
        (self.first / "PAUSE").touch()
        retry = launch40.trial_spec(
            launch40.candidate(self.plan, self.retry), self.retry
        )
        self.assertEqual(retry["previousSpend"]["probe40"], 0.3)
        self.journal(self.retry, retry, 3, [("210801/3/1/market/1", b"ok", 0.6)])
        launch40.archive_sources(self.retry, retry)
        with self.assertRaisesRegex(ValueError, "封存源码"):
            launch40.verify_archive(
                self.retry / "town-source.zip", {"source": {"daily40": "stale"}}
            )
        proof = {
            "ok": True,
            "manifest": policy.fingerprint(retry),
            "calls": 1,
            "cost": 0.6,
            "database": launch40.database_hash(self.retry),
        }
        path = self.retry / "verified.json"
        path.write_text(json.dumps(proof), encoding="utf8")
        spec = launch40.registration(self.plan, self.retry)
        self.assertEqual(spec["validatedBy"], "probe40b")
        self.assertEqual(launch40.budget(spec), 686.102546096)
        with self.assertRaisesRegex(ValueError, "不可省略"):
            launch40.registration(self.plan, self.first)
        path.write_text(json.dumps(dict(proof, database="stale")), encoding="utf8")
        with self.assertRaisesRegex(ValueError, "短试验证"):
            launch40.registration(self.plan, self.retry)

    def test_incomplete_receipts_prevent_retry(self):
        base = launch40.candidate(self.plan, self.first)
        trial = launch40.trial_spec(base, self.first)
        self.journal(self.first, trial, 1, [("210801/2/3/work/1", None, 0.2)])
        (self.first / "PAUSE").touch()
        with self.assertRaisesRegex(ValueError, "回执"):
            launch40.candidate(self.plan, self.retry)
