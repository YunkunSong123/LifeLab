"""Protect the meaning of each action under a change in answer format or order."""

import json
import unittest
from copy import deepcopy

from test_choice44 import daily_answer, fresh, run_day
from town import cognition17, policy
from town.v47 import cases, grouped, menu, report


class MenuStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        def send(key, route, messages):
            if "/social/" in key:
                return '{"action":"本次不参与"}'
            return daily_answer(json.loads(messages[1]["content"]), "本次不参与")

        log = run_day(fresh(), send)
        cls.row = next(row for k, row in log.items() if k.endswith("/work"))
        cls.view = cognition17.Presentation(cls.row["messages"], cls.row["mapping"], 256)

    def task(self, variant="names", order="base", attempt=1):
        form = menu.question(self.row["key"], self.view.messages, attempt, variant=variant)
        form = cases.arrange(form, order)
        work, leisure = cases.menu_order(form, self.view)
        key = "/".join((self.row["key"], variant, order, "example"))
        return cases.Task(key, "example", self.view, form, work, leisure)

    def test_every_name_maps_to_the_same_action_after_permutation(self):
        previous = deepcopy(self.view.messages)
        for order in cases.ORDERS:
            control = self.task("codes", order)
            for variant in ("names", "compare"):
                task = self.task(variant, order)
                self.assertEqual((task.work, task.leisure), (control.work, control.leisure))
                for name, code in task.form.actions.items():
                    for activity in task.form.activities:
                        row = task.evaluate(policy.encode({"pick": name, "leisure": activity}))
                        self.assertTrue(row["valid"])
                        self.assertEqual(row["pick"], self.view.mapping[code])
                        self.assertEqual(row["leisure"], activity)
        self.assertEqual(previous, self.view.messages)

    def test_names_cannot_be_guessed_or_substituted_by_codes(self):
        task = self.task()
        self.assertEqual(task.form.actions, self.task(attempt=3).form.actions)
        self.assertEqual(task.messages, self.task(order="repeat").messages)
        skip = {"pick": "本次不参与", "leisure": "不指定"}
        result = task.evaluate(policy.encode(skip))
        self.assertEqual((result["pick"], result["leisure"]), ("pass", "不指定"))
        for invalid in (
            {"pick": "不指定"}, {"pick": ["本次不参与"]}, {"pick": task.form.actions["本次不参与"]},
            {"leisure": "本次不参与"}, {"leisure": "游戏或阅读"}, {"pool": "合作"},
        ):
            self.assertFalse(task.evaluate(policy.encode({**skip, **invalid}))["valid"])
        self.assertFalse(task.evaluate('{"pick":"本次不参与","pick":"求职"}')["valid"])
        self.assertFalse(task.evaluate(None)["valid"])

    def test_financially_different_actions_keep_their_qualifiers(self):
        for title in ("用现有设备尝试招聘", "尝试购设备自营", "尝试购设备并招聘"):
            self.assertEqual(menu.action_name(title + "，先付工资"), title)
        with self.assertRaises(ValueError):
            menu.action_name("不在登记表内")

    def test_field_headings_never_change_the_legal_choices(self):
        original = self.task()
        separated = grouped.question(self.row["key"], self.view.messages, variant="grouped")
        self.assertEqual(separated.actions, original.form.actions)
        self.assertEqual(separated.activities, original.form.activities)
        self.assertEqual(separated.messages, grouped.group(deepcopy(original.form)).messages)
        fields = json.loads(separated.messages[1]["content"])
        self.assertEqual([x["pick"] for x in fields["pick 主行动单选"]], list(separated.actions))
        self.assertEqual([x["leisure"] for x in fields["leisure 休闲单选"]], list(separated.activities))
        self.assertNotIn("不指定", separated.actions)
        self.assertNotIn("本次不参与", separated.activities)
        self.assertIn("不指定", separated.activities)

    def test_code_cue_only_adds_the_identical_comparison_instruction(self):
        original = self.task("codes")
        altered = grouped.question(self.row["key"], self.view.messages, variant="codeCompare")
        self.assertEqual(original.messages[0], altered.messages[0])
        self.assertEqual(original.messages[1]["content"],
                         altered.messages[1]["content"].replace(menu.COMPARE, ""))

    def test_bad_replies_cannot_reduce_the_comparison_sample_in_only_one_arm(self):
        group = {}
        for variant in menu.VARIANTS:
            for order in cases.ORDERS:
                group[variant, order] = dict(valid=True, pick="pass", workRank=1)
        group["compare", "rotate"]["valid"] = False
        summary = report.matched([group], "pick", menu.VARIANTS)
        self.assertTrue(all(item["组数"] == 0 for item in summary.values()))
        self.assertEqual(report.matched([group], "pick", ["names"])["names"]["组数"], 1)
