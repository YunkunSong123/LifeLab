import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from town import server, watch27


class NetworkRecovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.log = self.folder / "progress.log"
        self.log.write_text(watch27.NETWORK_STOP, "utf8")
        self.db = sqlite3.connect(self.folder / "study.sqlite")
        self.addCleanup(self.db.close)
        with self.db:
            self.db.execute("CREATE TABLE calls(reply BLOB)")
            self.db.executemany(
                "INSERT INTO calls VALUES(?)",
                [(server.pack({"error": "URLError"}),)] * 3,
            )

    def test_outage_then_success(self):
        with (
            patch.object(watch27.time, "sleep") as wait,
            patch.object(watch27, "online", side_effect=[False, False, True]),
            patch.object(watch27, "resume", return_value=0) as resume,
        ):
            watch27.supervise(self.folder)
            self.assertEqual([r.args[0] for r in wait.call_args_list], [30, 60, 120])
            resume.assert_called_once_with(self.folder)

    def test_preserve_manual_pause(self):
        with (
            patch.object(
                watch27.time,
                "sleep",
                side_effect=lambda _: (self.folder / "PAUSE").touch(),
            ),
            patch.object(watch27, "resume") as resume,
        ):
            watch27.supervise(self.folder)
            resume.assert_not_called()

    def test_hard_stops(self):
        for reason in (
            "预算保护线",
            "已在日界暂停",
            "模型、分配、程序或世界条件发生变更",
            "完成",
        ):
            self.log.write_text(watch27.NETWORK_STOP + "\n" + reason, "utf8")
            self.assertFalse(watch27.retryable(self.folder))
        self.log.write_text(watch27.NETWORK_STOP, "utf8")
        for blob in [
            None,
            server.pack({"error": "HTTP 401", "halt": True}),
            server.pack({"error": "HTTP 402"}),
        ]:
            with self.db:
                self.db.execute("UPDATE calls SET reply=? WHERE rowid=1", (blob,))
            self.assertFalse(watch27.retryable(self.folder))
