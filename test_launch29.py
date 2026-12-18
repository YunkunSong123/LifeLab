import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from town import admit21, crisis29, launch21, launch28, launch29, meter21, server


class Formal29(unittest.TestCase):
    def test_resume_both_worlds(self):
        plan = admit21.plan21()
        # Shared sources moved on. Never permit a paid resume under changed code.
        with self.assertRaisesRegex(ValueError, "协议"):
            launch29.check(plan)
        spec = launch29.specification(plan)
        frozen = launch29.read(launch29.REGISTRATION)
        self.assertEqual({**spec, "source": frozen["source"]}, frozen)
        limit = launch29.TOTAL - sum(spec["previousSpend"].values())
        self.assertLessEqual(limit + sum(spec["previousSpend"].values()), 500)
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(launch21.STAGES, formal=([210801, 210802], 1)),
        ):
            path = Path(folder) / "study.sqlite"
            for run in range(2):
                journal = meter21.Journal(path, spec)
                with closing(journal.db):
                    meter = launch28.ReliableMeter(
                        journal, plan, limit, launch21.simulated, True
                    )
                    before = meter.spent
                    launch28.simulate(
                        journal,
                        plan,
                        meter,
                        session_type=crisis29.Session,
                        settings=crisis29.SETTINGS,
                        stage="offline29",
                    )
                    if run:
                        self.assertEqual(meter.spent, before)
                    for arm in (1, 2):
                        world = journal.latest(arm)
                        self.assertEqual(world["day"], 1)
                        self.assertTrue(world["cfg"]["crisis29"])
                        self.assertTrue(world["cfg"]["weighted29"])
                        log = server.unpack(
                            journal.db.execute(
                                "SELECT log FROM decisions WHERE id=? AND day=1", (arm,)
                            ).fetchone()[0]
                        )
                        self.assertTrue(
                            all(r["status"] == "valid" for r in log.values())
                        )
                        self.assertTrue(
                            any(
                                "病休救治" in r["messages"][1]["content"]
                                for r in log.values()
                            )
                        )
