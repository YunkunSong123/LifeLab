"""A parent can opt in to a short shift without skipping child care."""

import itertools
import unittest

from test_balance42 import simulation, town
from town import engine


def household(children=1):
    world = town()
    world["cfg"].update(care=0, public_care=False, flex_start=False)
    parent = world["people"][2]
    for _ in range(children):
        child = engine.resident(len(world["people"]), 0, [parent["id"]])
        child.update(saved_food=3, sleep_left=420)
        world["people"].append(child)
        parent["kids"].append(child["id"])
    return world, parent


class CareWorkTests(unittest.TestCase):
    def test_one_morning_offer_and_full_care_before_commute(self):
        world, parent = household()
        seen, log, _ = simulation(world, work=True)
        obs = seen[2, "work"]
        row = log["210801/1/2/work"]
        self.assertEqual(obs["分钟"], 540)
        self.assertIn("11:00", obs["照护后短班"])
        self.assertIn("11:30", obs["照护后短班"])
        self.assertTrue(
            all(k == "pass" or k.startswith("job") for k in row["mapping"].values())
        )
        self.assertFalse(
            {"hours", "asset", "housing", "pool"} & obs["可选顶层字段及合法值"].keys()
        )
        self.assertEqual(
            sum(
                e["kind"] == "choice" and e["actor"] == 2 and e["slot"] == "work"
                for e in world["evidence"]
            ),
            1,
        )
        for item in obs["选项"]:
            if row["mapping"][item["编号"]] == "pass":
                continue
            hours = item["预计常规自营小时"]
            self.assertLessEqual(hours, 4)
            self.assertIn(f"{hours}小时", item["行动"])
            self.assertEqual(
                item["预览"]["基础班次不含通勤"]["结束分钟"], 690 + 60 * hours
            )
            self.assertEqual(item["赶上晚市可用往返通勤分钟"], 1170 - 690 - 60 * hours)
        plan = parent["plan"]
        self.assertEqual(plan[1][:3], [420, 660, "照护孩子"])
        self.assertEqual(plan[2][:3], [660, 690, "早餐"])
        self.assertEqual(plan[3][2], "通勤去程")
        self.assertEqual(plan[4][4], "工作")
        self.assertEqual(plan[5][2], "通勤返程")
        self.assertTrue(all(a[1] == b[0] for a, b in itertools.pairwise(plan)))
        self.assertEqual(sum(parent["minutes"].values()), 1440)
        self.assertEqual(parent["minutes"]["工作"], 240)
        self.assertEqual(row["receipt"]["照护后自营分钟"], 240)
        self.assertEqual(row["receipt"]["照护结束分钟"], 660)

    def test_pass_leaves_care_intact_and_no_shift(self):
        world, parent = household()
        _, log, _ = simulation(world)
        row = log["210801/1/2/work"]
        self.assertEqual(row["result"][0], "pass")
        self.assertEqual(row["receipt"]["照护后自营分钟"], 0)
        self.assertEqual(parent["minutes"]["照护"], 240)
        self.assertEqual(parent["minutes"].get("通勤", 0), 0)
        self.assertEqual(parent["hours"], 0)

    def test_fatigued_parent_sees_actual_short_hours_and_production_costs(self):
        world, parent = household()
        parent.update(energy=0, sleep_left=370, debt=600)
        seen, log, _ = simulation(world, work=True)
        row = log["210801/1/2/work"]
        chosen = next(
            option
            for option in seen[2, "work"]["选项"]
            if row["mapping"][option["编号"]] == row["result"][0]
        )
        self.assertIn("2小时", chosen["行动"])
        self.assertEqual(chosen["预计常规自营小时"], 2)
        self.assertEqual(chosen["预览"]["基础班次不含通勤"]["结束分钟"], 760)
        self.assertEqual(row["receipt"]["工作分钟"], 120)
        quote = chosen["结算说明"]
        self.assertGreater(parent["units"], 0)
        self.assertEqual(
            parent["input_cost"] * quote["每批份数"],
            parent["units"] * quote["一批投入"],
        )
        self.assertEqual(
            row["receipt"]["当日经营损益"], parent["sales"] - parent["input_cost"]
        )

    def test_rule_agent_shortens_shift_and_booking_expires(self):
        world, parent = household()
        parent.update(energy=0, sleep_left=370, debt=600)
        engine.advance(world)
        self.assertEqual(parent["careShift42"], 610)
        self.assertEqual(parent["minutes"]["工作"], 120)
        world["cfg"]["public_care"] = True
        engine.advance(world)
        self.assertNotIn("careShift42", parent)

    def test_ineligible_parents_do_not_gain_an_offer(self):
        for case in ("legacy", "sick", "long_care", "worker", "employer"):
            with self.subTest(case=case):
                world, parent = household(2 if case == "long_care" else 1)
                if case == "legacy":
                    world["cfg"]["balance42"] = False
                elif case == "sick":
                    parent["restUntil"] = 1
                elif case in ("worker", "employer"):
                    worker, boss = parent, world["people"][3]
                    if case == "employer":
                        worker, boss = boss, worker
                    boss.update(tool=99, basis=140, work=4)
                    worker["contract"] = [boss["id"], 10, 7]
                engine.advance(world)
                self.assertNotIn("careShift42", parent)
                self.assertFalse(parent["hours"])
                self.assertFalse(
                    any(
                        e["kind"] == "choice"
                        and e["actor"] == 2
                        and e["slot"] == "work"
                        for e in world["evidence"]
                    )
                )
