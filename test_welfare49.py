"""Monthly post-hoc coverage must not rescore other questions or relax the experiment."""

import sqlite3
import unittest

import audit_welfare49 as welfare
from town import server


class MonthlyReview(unittest.TestCase):
    def review(self, raw, status="无效", value=None, **flags):
        record = {"kind": "满意度", "status": status, "value": value}
        reply = {"raw": raw, "finish": "stop", **flags}
        result = welfare.review_answer(reply, record)
        self.assertEqual(record, {"kind": "满意度", "status": status, "value": value})
        self.assertEqual((result["登记状态"], result["原评分"]), (status, value))
        return result

    def test_registered_zero_and_string_pick_survive(self):
        for raw, score in (
            ('{"pick":0}', 0),
            ('{"pick":"10"}', 10),
            ('{"satisfaction":6}', 6),
        ):
            result = self.review(raw, "有效", score)
            self.assertEqual(result["明确复核分"], score)
            self.assertEqual(result["含别名复核分"], score)
            self.assertEqual(result["复核字段"], "")
        with self.assertRaisesRegex(ValueError, "登记评分"):
            self.review('{"pick":5}', "有效", 4)

    def test_distinguish_explicit_and_generic_aliases(self):
        for field in ("满意度", "满意程度", "满意分数"):
            for value in (0, 5, 10):
                result = self.review(f'{{"{field}":{value}}}')
                self.assertEqual(result["复核字段"], field)
                self.assertEqual(result["明确复核分"], value)
                self.assertEqual(result["含别名复核分"], value)
        for field in ("满意", "评分", "score"):
            result = self.review(f'{{"{field}":8}}')
            self.assertIsNone(result["明确复核分"])
            self.assertEqual(result["含别名复核分"], 8)

    def test_disallowed_responses_are_not_imputed(self):
        with self.assertRaisesRegex(ValueError, "只允许复核"):
            welfare.review_answer(
                {"raw": '{"满意度":7}', "finish": "stop"},
                {"kind": "生活", "status": "无效", "value": None},
            )
        cases = (
            '{"满意度":5,"满意度":8}',
            '{"满意度":5,"解释":"好"}',
            '{"满意度":true}',
            '{"满意度":5.0}',
            '{"满意度":"7"}',
            '{"满意度":-1}',
            '{"满意度":11}',
            '{"满意度":NaN}',
            '{"当前心情":8}',
            '{"第几日":7}',
            "满意度是7",
            "[7]",
            None,
        )
        for raw in cases:
            with self.subTest(raw=raw):
                self.assertIsNone(self.review(raw)["含别名复核分"])
        for flags in (
            {"finish": "length"},
            {"finish": None},
            {"refusal": True},
            {"redacted": True},
        ):
            self.assertIsNone(self.review('{"满意度":7}', **flags)["含别名复核分"])
        self.assertIsNone(self.review("{}", "跳过")["含别名复核分"])

    def test_equal_weight_per_answer_and_missing_denominators(self):
        entries = [
            self.review('{"满意度":0}'),
            self.review('{"pick":9}', "有效", 9),
            self.review('{"满意程度":6}'),
            self.review('{"评分":9}'),
            self.review("{}", "跳过"),
            self.review('{"满意度":7}', finish="length"),
            self.review('{"当前心情":3}'),
        ]
        rows = [
            dict(entry, 模型="Llama", 日=30 if i == 0 else 60)
            for i, entry in enumerate(entries)
        ]
        total, group = welfare.all_ratings(rows)
        for row in (total, group):
            self.assertEqual(row["问卷数"], 7)
            self.assertEqual(row["原评分均值"], 9)
            self.assertEqual(row["明确复核分均值"], 5)
            self.assertEqual(row["含别名复核分均值"], 6)
            self.assertEqual(row["明确补认"], 2)
            for key in ("仅扩展补认", "跳过", "截断", "其他未识别"):
                self.assertEqual(row[key], 1)
        self.assertIsNone(welfare.rating_summary(30, "Llama", rows[:1])["原评分均值"])
        self.assertEqual(welfare.all_ratings([]), [])

    def test_network_retry_counts_once_and_changed_digest_fails(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE calls(k PRIMARY KEY,model,digest,reply)")
        key = "210801/60/37/probe/满意度"
        record = {"kind": "满意度", "status": "无效", "value": None}
        db.execute(
            "INSERT INTO calls VALUES(?, 'model', 'A', ?)",
            (key, server.pack({"error": "HTTP 429"})),
        )
        reply = server.pack({"finish": "stop", "raw": '{"满意程度":8}'})
        db.execute(
            "INSERT INTO calls VALUES(?, 'model', 'A', ?)", (key + "/net/1", reply)
        )
        result = welfare.checked_survey(db, key, "model", record)
        self.assertEqual((result["网络重试次数"], result["明确复核分"]), (1, 8))
        db.execute("UPDATE calls SET digest='B' WHERE k=?", (key,))
        with self.assertRaisesRegex(ValueError, "不一致"):
            welfare.checked_survey(db, key, "model", record)
        db.execute("UPDATE calls SET digest='A',reply=? WHERE k=?", (reply, key))
        with self.assertRaisesRegex(ValueError, "唯一"):
            welfare.checked_survey(db, key, "model", record)
