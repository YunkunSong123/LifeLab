"""Distinguish corrected replies from isolated misses and repeated loss of decisions."""

import sqlite3
import unittest
from contextlib import closing

from test_scope34 import social_view
from town import audit30, limited34, policy, scope34, server


class Calibration(unittest.TestCase):
    def test_first_format_error_changes_layout_without_changing_the_letter(self):
        view = social_view()
        text = "你愿意和我合办果酱教学吗？"
        draft = policy.encode({"pick": "206", "to": "周辰#9", "message": text})
        replies = iter(
            ['{"intent":"发起人"}', '{"intent":"果酱"}', '{"decision":"确认"}']
        )
        prompts = []

        def send(field, number, messages):
            prompts.append(messages)
            return next(replies)

        final, record = scope34.authorize(
            view, "social", draft, send, protocol=limited34, allow_format_miss=True
        )
        self.assertEqual(final, draft)
        self.assertEqual(prompts[0], limited34.request(text, False, False))
        self.assertEqual(prompts[1], limited34.reselect(text, False, 1))
        self.assertEqual(record["checks"][0]["decision"], "确认")
        self.assertEqual(
            scope34.replay(view, "social", draft, record, protocol=limited34),
            (final, prompts),
        )

    def test_non_text_or_missing_receipt_cannot_be_ignored(self):
        draft = policy.encode(
            {"pick": "206", "to": "周辰#9", "message": "一起开课吧。"}
        )
        for failure in (None, ConnectionError("传输中断")):

            def send(field, number, messages, failure=failure):
                if isinstance(failure, ConnectionError):
                    raise failure
                return failure

            with self.assertRaises(ConnectionError if failure else ValueError):
                scope34.authorize(
                    social_view(),
                    "social",
                    draft,
                    send,
                    protocol=limited34,
                    allow_format_miss=True,
                )

    def test_rolling_guard_counts_only_unresolved_windows_in_the_same_world(self):
        counts = {"技术未执行窗口": 1, "技术未执行窗口/模型甲": 1}
        model = server.pack({"decisionAudit": counts})
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE frames(id,day,model)")
            db.executemany(
                "INSERT INTO frames VALUES(?,?,?)",
                [(1, 2, model), (1, 7, model), (2, 8, model)],
            )
            with self.assertRaisesRegex(ValueError, "同一模型"):
                audit30.check_frequency(db, 1, 8, counts)
            audit30.check_frequency(db, 1, 9, counts)
            audit30.check_frequency(
                db, 1, 8, {"技术未执行窗口": 1, "技术未执行窗口/模型乙": 1}
            )
            audit30.check_frequency(db, 1, 8, {"复核重试": 500})
            with self.assertRaisesRegex(ValueError, "当日"):
                audit30.check_frequency(db, 1, 8, {"技术未执行窗口": 5})
