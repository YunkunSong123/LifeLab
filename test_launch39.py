"""Freeze checks and cumulative costs for the invitation experiment. No dispatch."""

import json
import sqlite3
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from town import admit21, launch29, launch38, launch39, policy


class Launch39Test(unittest.TestCase):
    def setUp(self):
        self.plan = admit21.plan21()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.first = base / "probe39"
        self.retry = base / "probe39b"
        self.enterContext(patch.multiple(launch39, TRIAL=self.first, RETRY=self.retry))
        # Exercise 0.33 against its original sources, not today's working tree.
        # Registration files also allow an offline checkout without paid journals.
        archive = launch39.FOLDER / "town-source.zip"
        if archive.is_file():
            original = self.enterContext(zipfile.ZipFile(archive))
            self.enterContext(patch.object(launch39, "ROOT", zipfile.Path(original)))
        self.enterContext(
            patch.object(
                launch39.launch30, "specification", side_effect=self.historical_sources
            )
        )
        if not (launch38.FOLDER / "study.sqlite").exists():
            self.enterContext(
                patch.object(
                    launch39,
                    "control",
                    side_effect=lambda: (
                        launch29.read(launch38.REGISTRATION),
                        launch29.read(launch39.REGISTRATION)["previousSpend"][
                            "formal32"
                        ],
                    ),
                )
            )

    @staticmethod
    def historical_sources(plan):
        base = launch29.read(launch39.launch30.REGISTRATION)
        base.pop("trial37")
        base["models"] = plan["models"]
        frozen = launch29.read(launch39.REGISTRATION)
        base["source"] = {key: frozen["source"][key] for key in base["source"]}
        return base

    def journal(self, folder, trial, last, fees):
        folder.mkdir()
        raw = json.dumps(trial)
        (folder / "manifest.json").write_text(raw, "utf8")
        with closing(sqlite3.connect(folder / "study.sqlite")) as db, db:
            db.execute("CREATE TABLE meta(spec)")
            db.execute("INSERT INTO meta VALUES(?)", (raw,))
            db.execute("CREATE TABLE frames(id,day)")
            db.execute("INSERT INTO frames VALUES(1,?)", (last,))
            db.execute("CREATE TABLE calls(k,reply,fee)")
            db.executemany("INSERT INTO calls VALUES(?,?,?)", fees)

    def test_control_and_variant(self):
        prior = launch29.read(launch38.REGISTRATION)
        spec = launch39.candidate(self.plan, self.first)
        self.assertEqual(spec["settings"], {**prior["settings"], "invite39": True})
        for field in ("models", "assignments", "exchange", "days", "endpoints"):
            self.assertEqual(spec[field], prior[field])
        self.assertEqual(spec["previousSpend"]["formal32"], 7.23872628)
        self.assertEqual(launch39.budget(spec), 709.798662512)
        self.assertEqual(
            set(spec["source"]), set(prior["source"]) | set(launch39.NEW_SOURCES)
        )
        trial = launch39.trial_spec(spec, self.first)
        self.assertEqual((trial["seed"], trial["days"]), (210801, 3))
        self.assertEqual(launch39.budget(trial), 3)

    def test_retry_charges_all_attempts_and_requires_bound_proof(self):
        base = launch39.candidate(self.plan, self.first)
        trial = launch39.trial_spec(base, self.first)
        self.journal(
            self.first,
            trial,
            1,
            [
                ("210801/1/1/work/1", b"receipt", 0.1),
                ("210801/2/2/work/1", b"transport", 0.2),
            ],
        )
        with self.assertRaisesRegex(ValueError, "未暂停"):
            launch39.first_trial_cost(base["previousSpend"])
        (self.first / "PAUSE").touch()
        revised = launch39.candidate(self.plan, self.retry)
        self.assertEqual(revised["previousSpend"]["probe39"], 0.3)
        retry = launch39.trial_spec(revised, self.retry)
        self.journal(self.retry, retry, 3, [("210801/3/1/social/action/1", b"ok", 0.6)])
        proof = {
            "ok": True,
            "manifest": policy.fingerprint(retry),
            "calls": 1,
            "cost": 0.6,
            "database": launch39.database_hash(self.retry),
        }
        path = self.retry / "verified.json"
        path.write_text(json.dumps(proof), "utf8")
        spec = launch39.registration(self.plan, self.retry)
        self.assertEqual(spec["validatedBy"], "probe39b")
        self.assertEqual(launch39.budget(spec), 708.898662512)
        path.write_text(json.dumps(dict(proof, database="stale")), "utf8")
        with self.assertRaisesRegex(ValueError, "邀约短试"):
            launch39.registration(self.plan, self.retry)

    def test_missing_receipt_and_insufficient_funds_block_retry(self):
        trial = {
            "stage": "probe39",
            "predecessor": launch39.CONTROL,
            "previousSpend": {},
            "cap": 3,
        }
        self.journal(self.first, trial, 1, [("210801/2/3/work/1", None, 0.2)])
        (self.first / "PAUSE").touch()
        with self.assertRaisesRegex(ValueError, "回执"):
            launch39.first_trial_cost({})
        with self.assertRaisesRegex(ValueError, "预算"):
            launch39.budget(
                {"combinedLimit": 800, "previousSpend": {"old": 798}, "cap": 3}
            )
