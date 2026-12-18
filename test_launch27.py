"""The shared formal loop must never substitute legacy day-zero settings."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from town import admit21, launch21, launch27, meter21, monitor22


class RestartTests(unittest.TestCase):
    def test_glm_spacing_without_network(self):
        plan = admit21.plan21()
        with tempfile.TemporaryDirectory() as folder:
            journal = meter21.Journal(Path(folder) / "study.sqlite", {})
            try:
                meter = launch27.FormalMeter(journal, plan, 5, launch21.simulated)
                messages = [
                    {"role": "system", "content": "offline"},
                    {"role": "user", "content": "test"},
                ]
                for i in range(2):
                    meter(str(i), launch27.GLM, messages)
                gap = journal.db.execute(
                    "select max(started)-min(started) from calls"
                ).fetchone()[0]
                self.assertGreaterEqual(gap, launch27.GLM_INTERVAL - 0.05)
            finally:
                journal.db.close()

    def test_new_towns_and_resume(self):
        plan = admit21.plan21()
        seeds = [210801, 210802]
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(launch21.STAGES, formal=(seeds, 1)),
        ):
            path = Path(folder) / "study.sqlite"
            spec = launch27.specification(plan)
            for attempt in range(2):
                journal = meter21.Journal(path, spec)
                try:
                    meter = launch27.FormalMeter(
                        journal, plan, 5, launch21.simulated, True
                    )
                    before = meter.spent
                    launch27.initialize(journal, plan, meter)
                    launch21.simulate(
                        "formal", plan, journal, meter, work_info=True, survival=True
                    )
                    if attempt:
                        self.assertEqual(before, meter.spent)
                    for arm, seed in enumerate(seeds, 1):
                        w = journal.latest(arm)
                        self.assertEqual((w["seed"], w["day"]), (seed, 1))
                        self.assertTrue(w["cfg"]["equalRebate27"])
                        self.assertTrue(w["cfg"]["living27"])
                        self.assertIn("strain", w["people"][0])
                        self.assertEqual(
                            monitor22.snapshot(journal.db, arm)["stage"], "formal27"
                        )
                    self.assertEqual(
                        journal.db.execute(
                            "select count(*) from calls where k like '%/probe/%'"
                        ).fetchone()[0],
                        200,
                    )
                finally:
                    journal.db.close()
