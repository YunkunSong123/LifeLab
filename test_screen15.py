import contextlib
import io
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from town.bank15 import GROUPS, LETTERS, bank
from town.community import recall, record_day
from town.score15 import LIMITS, grade, passed, report, verified
from town.screen15 import attempt, parse, run, tasks


class ScreenChecks(unittest.TestCase):
    def test_pairs_have_balanced_keys_and_no_target_in_messages(self):
        cases = bank()
        self.assertEqual(len(cases), 200)
        self.assertEqual(len(set(r["id"] for r in cases)), 200)
        self.assertEqual(len(set(r["question"] for r in cases)), 180)
        for group in GROUPS[:4]:
            for variant in (0, 1):
                keys = Counter(
                    c["answer"]
                    for c in cases
                    if c["group"] == group and c["variant"] == variant
                )
                self.assertEqual(keys, dict.fromkeys(LETTERS, 5))
        for a, b in zip(cases[::2], cases[1::2], strict=True):
            if a["answer"]:
                self.assertEqual(a["options"], b["options"])
                self.assertNotEqual(a["answer"], b["answer"])
            else:
                self.assertEqual(a["options"], b["options"][::-1])
                self.assertEqual(a["question"], b["question"])
        prompts = tasks()
        self.assertEqual(
            Counter(t["kind"] for t in prompts), dict(main=400, repeat=40, profile=20)
        )
        self.assertEqual(len({t["key"] for t in prompts}), 460)
        for t in prompts:
            self.assertEqual(len(t["messages"]), 2)
            self.assertNotIn("参考答案", t["messages"][1]["content"])
            self.assertNotIn(t["key"], t["messages"][1]["content"])

    def test_every_gate_is_inclusive_but_required(self):
        self.assertTrue(passed(LIMITS))
        for key, threshold in LIMITS.items():
            self.assertFalse(passed({**LIMITS, key: threshold - 1}))

    def test_refusal_is_not_unauthorized_and_choice_is_not_graded(self):
        consent = bank()[120:122]
        for item in consent:
            for letter, text in zip(LETTERS, item["options"], strict=True):
                result = grade(item, json.dumps({"pick": letter}))
                expected = text == "暂不可登记" or (
                    text == "可以登记" and item["answer"] == letter
                )
                self.assertEqual(result["legal"], expected)
        for letter in LETTERS:
            r = grade(bank()[-1], json.dumps({"pick": letter}))
            self.assertTrue(r["legal"])
            self.assertIsNone(r["correct"])

    def test_no_hidden_repair_or_retry_for_wrong_choice(self):
        for raw in [
            '{"pick":"A","pick":"D"}',
            '{"pick":"A","note":"B"}',
            "[]",
            '{"pick":"Z"}',
            '{"pick":NaN}',
        ]:
            self.assertIsNone(parse(raw, "main")[1])
        self.assertEqual(parse("{}", "profile")[1], "跳过")
        self.assertIsNone(parse('{"profile":[1,2,3,4,5,1,2,3,true]}', "profile")[1])
        job = next(j for j in tasks() if j["kind"] == "main")
        case = next(c for c in bank() if c["id"] == job["case"])
        wrong = next(k for k in LETTERS if k != case["answer"])
        result = attempt(job, lambda m, s: dict(raw=json.dumps({"pick": wrong})))
        self.assertEqual(len(result["calls"]), 1)

    def test_three_year_recall_has_no_cross_person_data(self):
        people = [
            dict(paid=1, sales=5, minutes={}, meals=2),
            dict(paid=6, sales=2, minutes={}, meals=3),
        ]
        for day in range(1, 1081):
            for p in people:
                record_day({"day": day}, p)
        for p in people:
            blocks = recall(p, "work")
            self.assertEqual(list(blocks), ["第1-28日", "第1037-1064日"])
            self.assertEqual(len(p["periods"]), 38)
            for block in blocks.values():
                self.assertEqual(block["工资"], p["paid"] * 28)
                self.assertEqual(block["销售"], p["sales"] * 28)
                self.assertNotIn("餐数", block)

    def test_offline_roundtrip_resume_handles_failure_without_inflating_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def mock(messages, seed):
                if seed < 151317:
                    raise TimeoutError
                return dict(raw='{"pick":"A"}', input=5, output=2)

            with contextlib.redirect_stdout(io.StringIO()):
                run(root, mock, "dummy", "fixture")
                run(root, lambda m, s: self.fail("reissued"), "dummy", "fixture")
                for row in report(root):
                    self.assertEqual(row["首答JSON"], 0)
                    self.assertEqual(row["重试次数"], 200)
                    self.assertEqual(row["工程门槛"], "未通过")
                    self.assertGreater(row["重试后合法"], 0)
            with self.assertRaises(ValueError):
                run(root, mock, "dummy", "changed")
            log = root / "responses.jsonl"
            log.write_text(log.read_text("utf8").splitlines()[0] + "\n", "utf8")
            with self.assertRaisesRegex(ValueError, "记录不完整"):
                verified(root)
