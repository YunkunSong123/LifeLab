"""Receipt and budget checks using an isolated temporary ledger."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from town import launch39


class Launch39Test(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.first = base / "probe39"
        self.enterContext(patch.object(launch39, "TRIAL", self.first))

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
