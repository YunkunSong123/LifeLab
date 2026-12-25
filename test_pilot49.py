"""Regression checks for the paid study's boundaries, using no network or local ledger."""

import json
import unittest

from town import admit21, clockwork, engine, launch44, reply39
from town.pilot49 import cases
from town.v48 import study
from town.v48c import recovery
from town.v49a import checks
from town.v49a import study as combined


class PairedWork(unittest.TestCase):
    def test_one_changed_factor_and_exact_repeat(self):
        with recovery.version(), study.runtime():
            tasks = list(cases.work_items(admit21.plan21()))
        sample = {}
        for task in tasks:
            seed, day, actor, slot, version, order, model = task.key.split("/")
            key = (seed, day, actor, slot, model)
            sample.setdefault(key, {})[version, order] = task
        self.assertEqual(len(sample), 5 * cases.SAMPLE)
        for pairs in sample.values():
            for version in ("old", "new"):
                base = pairs[version, "base"]
                self.assertEqual(base.messages, pairs[version, "repeat"].messages)
                self.assertEqual(base.work[::-1], pairs[version, "workReverse"].work)
                self.assertEqual(base.leisure, pairs[version, "workReverse"].leisure)
                self.assertEqual(base.work, pairs[version, "tired"].work)
                low = json.loads(pairs[version, "tired"].messages[1]["content"])
                self.assertEqual(low["精力"], 40)
                self.assertEqual("工作体验" in low, version == "new")
            self.assertEqual(pairs["old", "base"].work, pairs["new", "base"].work)

    def test_invalid_answers_exclude_both_arms_only_for_matched_estimates(self):
        rows = []
        for actor in (1, 2):
            for version in ("old", "new"):
                for order in ("base", "repeat", "workReverse", "tired"):
                    rows.append(
                        {
                            "slot": "work",
                            "model": "m",
                            "resident": actor,
                            "input": 1,
                            "variant": version,
                            "order": order,
                            "valid": (actor, version, order) != (2, "new", "base"),
                            "workRank": 1,
                            "pick": "b" if order == "workReverse" else "a",
                        }
                    )
        result = checks.paired_results(rows)
        self.assertEqual(result["pairs"], 1)
        self.assertEqual(result["old"]["valid"], 8)
        self.assertEqual(result["new"]["valid"], 7)
        self.assertEqual(result["new"]["reversalExcess"], 1)

    def test_no_paid_registration_or_rule_leaks(self):
        original = (
            study.TRIAL,
            launch44.FOLDER,
            engine.update_person,
            clockwork.produce,
            reply39.prompt,
        )
        with combined.version({}), study.runtime():
            self.assertEqual(launch44.TRIAL, combined.TRIAL)
            self.assertEqual(launch44.FOLDER, combined.FOLDER)
            self.assertNotEqual(launch44.FOLDER, recovery.FOLDER)
            self.assertIsNot(reply39.prompt, original[-1])
            self.assertIsNot(clockwork.produce, original[-2])
        self.assertEqual(
            original,
            (study.TRIAL, launch44.FOLDER, engine.update_person, clockwork.produce, reply39.prompt),
        )
