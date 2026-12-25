"""Monitor metadata comes from the selected journal's own directory."""

import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from town import monitor22


class MonitorTests(unittest.TestCase):
    def test_trial_and_formal_expose_status_without_changing_formal31(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(
                "CREATE TABLE meta(spec TEXT);"
                "CREATE TABLE calls(elapsed REAL, fee REAL);"
                "CREATE TABLE frames(id INTEGER, day INTEGER);"
            )
            for stage in ("probe38", "formal32", "formal31"):
                with self.subTest(stage=stage):
                    self.assertIn(stage, monitor22.EXTRA_STAGES)
                    db.execute(
                        "INSERT OR REPLACE INTO meta(rowid, spec) VALUES(1, ?)",
                        (json.dumps({"stage": stage, "days": 2}),),
                    )
                    snap = monitor22.snapshot(db)
                    self.assertEqual(snap["stage"], stage)
                    self.assertEqual("runStatus" in snap, stage != "formal31")
                    self.assertEqual("socialAlert" in snap, stage != "formal31")

    def test_pid_and_pause(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            pidfile = folder / "experiment.pid"
            self.assertEqual(monitor22.runner_status(folder), (None, "未知"))
            pidfile.write_text("-1", encoding="utf8")
            self.assertEqual(monitor22.runner_status(folder), (None, "未知"))
            pidfile.write_text(str(os.getpid()), encoding="utf-8-sig")
            self.assertEqual(monitor22.runner_status(folder), (os.getpid(), "运行中"))
            pause = folder / "PAUSE"
            pause.touch()
            self.assertEqual(monitor22.runner_status(folder)[1], "运行中，已请求暂停")
            with patch.object(monitor22, "process_alive", return_value=False):
                self.assertEqual(monitor22.runner_status(folder)[1], "已暂停")
                pause.unlink()
                self.assertEqual(monitor22.runner_status(folder)[1], "无进程")
            with patch.object(monitor22, "process_alive", side_effect=PermissionError):
                self.assertEqual(monitor22.runner_status(folder)[1], "未知")
            self.assertFalse((folder / "writer.lock").exists())

    def test_read_only_status_and_warning(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            path = folder / "study.sqlite"
            with closing(sqlite3.connect(path)) as db:
                db.executescript(
                    "CREATE TABLE meta(spec TEXT);"
                    "CREATE TABLE calls(elapsed REAL, fee REAL);"
                    "CREATE TABLE frames(id INTEGER, day INTEGER);"
                )
                db.execute(
                    "INSERT INTO meta VALUES(?)",
                    (json.dumps({"stage": "formal32", "days": 1080}),),
                )
                db.commit()
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
                snap = monitor22.snapshot(db)
                self.assertEqual(snap["runStatus"], "未知")
                self.assertIsNone(snap["socialAlert"])
                alert = {
                    "day": 15,
                    "world": 1,
                    "model": "sample",
                    "missed": 3,
                    "targets": 140,
                }
                with (folder / "guard38.jsonl").open("wb") as stream:
                    for item in (dict(alert, day=12), alert, dict(alert, targets=0)):
                        stream.write(json.dumps(item).encode() + b"\n")
                    stream.write(b'{"day":16,')
                self.assertEqual(
                    monitor22.snapshot(db)["socialAlert"], dict(alert, ratio=3 / 140)
                )
