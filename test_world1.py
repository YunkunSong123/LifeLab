"""Exercise real dispatch and restart with all provider I/O replaced."""
import csv
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from town import world1


class WorldOneTests(unittest.TestCase):
    def test_restart_and_export(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            pause = folder / "PAUSE"
            sent = []
            keys = {"Featherless": "fake-feather", "OpenRouter": "fake-router"}

            def post(route, body, key):
                self.assertEqual(key, keys[route["service"]])
                sent.append(route["model"])
                if len(sent) == 10:
                    pause.touch()
                return world1.simulate(route, body)

            with (
                patch.object(world1, "FOLDER", folder),
                patch.object(world1.routes16, "credentials", return_value=keys),
                patch.object(world1.transport, "post", post),
                patch("socket.getaddrinfo", side_effect=AssertionError("network disabled")),
            ):
                spec = world1.registration(100, 1)
                world1.seal(spec)
                with self.assertRaisesRegex(ValueError, "暂停"):
                    world1.run(folder, spec, 1)
                pause.unlink()
                world1.seal(spec)
                world1.run(folder, spec, 1)
                self.assertEqual(len(set(sent)), 5)
                with closing(sqlite3.connect(folder / "study.sqlite")) as db:
                    count = db.execute("SELECT count(*) FROM calls").fetchone()[0]
                    self.assertEqual(count, len(sent))
                world1.export_metrics()
                with (folder / "metrics.csv").open(encoding="utf-8-sig") as stream:
                    self.assertEqual(len(list(csv.DictReader(stream))), 2)

    def test_budget(self):
        for budget in (float("nan"), float("inf"), -1):
            with self.assertRaises(ValueError):
                world1.registration(budget)
        self.assertEqual(world1.remaining(world1.registration()), 0)
