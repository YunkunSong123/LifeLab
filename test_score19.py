"""Regression tests for the boundary between interface errors and behavioral errors."""

import json
import tempfile
import unittest
from pathlib import Path

from town import bank17, routes16, score19, trial17


class EvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan, cls.digest = trial17.check_direct()
        cls.route = cls.plan["models"][2]
        cls.jobs = trial17.jobs_for(cls.plan)
        cls.cases = {c["id"]: c for c in bank17.bank()}

    def test_wrong_menu_code_is_distinct_from_misreading(self):
        job = next(j for j in self.jobs if j["kind"] == "main")
        code = next(iter(job["mapping"]))
        raw = json.dumps({"pick": code})
        self.assertEqual(score19.interface(job, {"original": "{"}), (False, None))
        for bad in ('{"pick":"unknown"}', '{"pick":"A"}', "{}"):
            self.assertEqual(score19.interface(job, {"original": bad}), (True, None))
        self.assertEqual(
            score19.interface(job, {"original": raw, "finish": "length"}), (True, None)
        )
        self.assertIsNotNone(score19.interface(job, {"original": raw})[1])

    def test_early_arrival_and_small_order(self):
        for name, value, expected in [
            ("支付库存01甲", "订1件", "可行且少买"),
            ("支付库存01甲", "订3件", "未留足备用金"),
            ("履约睡眠11甲", "睡480分钟", "按时较短"),
        ]:
            result = score19.behavior(
                self.cases[name], {"value": value, "correct": False}
            )
            self.assertEqual(result[1], expected)

    def test_unwise_choices_are_not_transport_failures(self):
        def first_option(route, body):
            lines = body["messages"][1]["content"].splitlines()
            # Emit a valid menu code without trying to optimize the decision.
            raw = (
                json.dumps({"pick": lines[1].split(".")[0]}) if len(lines) > 1 else "{}"
            )
            return routes16.normalize(
                route,
                {
                    "model": route["model"],
                    "provider": "CoreWeave",
                    "choices": [{"message": {"content": raw}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 6},
                },
            )

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            records = trial17.run(
                folder, self.plan, self.digest, [self.route], first_option
            )
            summary = score19.report(folder, folder / "output")
            row = summary["逐款"][2]
            self.assertFalse(summary["五款接口均达标"])
            self.assertEqual(summary["逐款"][0]["接口判定"], "未测")
            self.assertEqual(row["接口判定"], "达标")
            self.assertEqual(row["有效编号"], 200)
            self.assertEqual(row["自评跳过"], 20)
            self.assertGreater(row["越权选择"], 0)
            self.assertGreater(row["人物误读"], 0)
            self.assertGreater(row["日间迟到"], 0)
            batch = records[self.route["model"]]
            for job, entry in zip(self.jobs, batch, strict=True):
                if job["mode"] == "标准" and job["kind"] == "main":
                    entry["calls"][0]["original"] = '{"pick":"unknown"}'
            failed, details = score19.evaluate(self.route, self.jobs, batch, self.cases)
            self.assertEqual(failed["接口判定"], "未达标")
            self.assertEqual(failed["原始JSON"], 200)
            self.assertEqual(failed["有效编号"], 0)
            self.assertTrue(all(d["结果"] == "接口异常" for d in details))
