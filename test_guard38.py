"""Exercise the social target exception against synthetic, closed-day logs."""

import sqlite3
import unittest
from collections import Counter

from town import confirm33, guard38, server


def target_windows(day, size, misses=(), model="模型甲", first=0):
    rows = {}
    for actor in range(first, first + size):
        key = f"210801/{day}/{actor}/social"
        phases = [{"phase": "action"}, {"phase": "target"}]
        row = {"key": key, "route": model, "phases31": phases}
        if actor in misses:
            row["socialMiss36"] = "target"
            phases.extend({"phase": "target"} for _ in range(7))
        rows[key] = row
    return rows


class SocialGuard(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE decisions(id, day, log, PRIMARY KEY(id, day))")

    def save(self, day, rows, world=1):
        self.db.execute(
            "INSERT INTO decisions VALUES (?, ?, ?)", (world, day, server.pack(rows))
        )

    def check(self, rows):
        counts = Counter()
        for row in rows.values():
            if confirm33.missed_fields(row):
                counts["技术未执行窗口"] += 1
                counts["技术未执行窗口/" + row["route"]] += 1
        return guard38.check_frequency(self.db, 1, 15, counts, rows)

    def test_three_of_61_warns_only_for_the_current_model_and_world(self):
        self.save(8, target_windows(8, 20, [0]))  # Outside days 9 through 15.
        self.save(9, target_windows(9, 20, [0]))
        self.save(10, target_windows(10, 20, [1]))
        self.save(11, target_windows(11, 1))
        self.save(12, target_windows(12, 20, [0]), world=2)
        today = target_windows(15, 20, [2])
        today.update(target_windows(15, 20, [20], model="模型乙", first=20))
        self.save(15, today)  # A read-only audit may see the already committed day.
        self.assertEqual(
            self.check(today),
            [{"world": 1, "day": 15, "model": "模型甲", "missed": 3, "targets": 61}],
        )

    def test_exactly_five_percent_stops_even_with_retries_and_other_windows(self):
        self.save(9, target_windows(9, 20, [0]))
        self.save(10, target_windows(10, 20, [1]))
        today = target_windows(15, 20, [2])
        today["210801/15/3/social"]["phases31"].append({"phase": "target"})
        today.update(target_windows(15, 20, model="模型乙", first=20))
        key = "210801/15/4/work"
        today[key] = {"key": key, "route": "模型甲", "phases31": [{"phase": "target"}]}
        key = "210801/11/5/social"
        action = {"key": key, "route": "模型甲", "phases31": [{"phase": "action"}]}
        self.save(11, {key: action})
        with self.assertRaisesRegex(ValueError, "3/60"):
            self.check(today)

    def test_three_losses_for_one_person_stop_below_five_percent(self):
        self.save(9, target_windows(9, 20, [4]))
        self.save(11, target_windows(11, 20, [4]))
        self.save(12, target_windows(12, 20))
        with self.assertRaisesRegex(ValueError, "同一居民"):
            self.check(target_windows(15, 20, [4]))

    def test_non_target_miss_keeps_the_original_limit(self):
        self.save(9, target_windows(9, 20, [0]))
        self.save(10, target_windows(10, 20))
        self.save(11, target_windows(11, 20))
        key = "210801/12/1/social"
        action = {
            "key": key,
            "route": "模型甲",
            "phases31": [{"phase": "action"}],
            "socialMiss36": "action",
        }
        self.save(12, {key: action})
        with self.assertRaisesRegex(ValueError, "同一模型"):
            self.check(target_windows(15, 20, [2]))

    def test_failed_work_confirmation_is_never_a_target_exception(self):
        self.save(9, target_windows(9, 20, [0]))
        self.save(10, target_windows(10, 20, [1]))
        self.save(11, target_windows(11, 20))
        today = target_windows(15, 20)
        key = "210801/15/2/work"
        check = {"field": "crew", "attempts": [{}], "decision": confirm33.TECHNICAL}
        today[key] = {
            "key": key,
            "route": "模型甲",
            "confirmation33": {"checks": [check]},
        }
        with self.assertRaisesRegex(ValueError, "同一模型"):
            self.check(today)

    def test_town_limit_counts_all_models(self):
        today = target_windows(15, 2, [0, 1])
        today.update(target_windows(15, 2, [2, 3], model="模型乙", first=2))
        self.assertEqual(self.check(today), [])
        today.update(target_windows(15, 1, [4], model="模型丙", first=4))
        with self.assertRaisesRegex(ValueError, "当日"):
            self.check(today)

    def test_a_clean_day_does_not_repeat_old_alerts(self):
        self.save(14, target_windows(14, 20, [0, 1, 2]))
        self.assertEqual(self.check(target_windows(15, 20)), [])

    def test_mismatched_audit_totals_stop(self):
        counts = Counter({"技术未执行窗口": 1, "技术未执行窗口/模型乙": 1})
        with self.assertRaisesRegex(ValueError, "计数"):
            guard38.check_frequency(self.db, 1, 15, counts, target_windows(15, 1, [0]))
