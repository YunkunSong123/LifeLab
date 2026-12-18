"""Exercise the full work menu with offline answers and no external providers."""

import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

from town import audit30, engine, launch39, policy, session33, structure

PLAN = {"models": [{"model": f"offline-{i}"} for i in range(5)]}


def town():
    settings = dict(
        launch39.SETTINGS,
        daily40=True,
        event_rate=0,
        scenario="automation",
        shock_day=1,
        seats=5,
    )
    world = engine.create(5, 210801, settings)
    for person in world["people"]:
        person.update(work=0, saved_food=9)
    return world


def run_day(world, actions=None):
    """Choose from the actual labelled menus, with no external transport."""
    actions = actions or {}

    def send(key, route, messages):
        _, _, actor, slot, phase, *_ = key.split("/")
        if phase == "confirm":
            return policy.encode({"decision": "确认"})
        if slot == "social":
            return policy.encode({"action": "本次不参与"})
        options = json.loads(messages[1]["content"])["选项"]
        action = (
            actions.get(int(actor), "本次不参与") if slot == "work" else "本次不参与"
        )
        if action == "自营":
            item = next(x for x in options if "按当前余额预计自营小时" in x)
        else:
            item = next(x for x in options if x["行动"].startswith(action))
        return policy.encode({"pick": item["编号"]})

    with ThreadPoolExecutor(2) as pool:
        session = session33.ContinuingSession(world, PLAN, pool, send)
        engine.advance(world, decisions=session)
    _, errors = audit30.check_day(world, session.log)
    if errors:
        raise AssertionError(errors)
    return {
        int(key.split("/")[2]): record
        for key, record in session.log.items()
        if key.endswith("/work")
    }


class ReturnToWorkTests(unittest.TestCase):
    def test_three_real_classes_then_normal_work_without_aggregate_demand(self):
        world = town()
        for day in (1, 2, 3):
            self.assertFalse(run_day(world))
            for person in world["people"]:
                self.assertEqual(person["training"], day)
                self.assertEqual(person["last_class"], day)
                self.assertIsNone(person["returned"])
                self.assertIn([540, 660, "转岗培训", 3, "学习"], person["plan"])
            if day == 1:
                self.assertIn("求职或自营", world["shock"]["description"])

        old = deepcopy(world)
        old["cfg"].pop("daily40")
        self.assertFalse(run_day(old))
        self.assertTrue(all(p["returned"] is None for p in old["people"]))

        records = run_day(world, {1: "自营"})
        self.assertEqual(world["matches"], 0)
        self.assertEqual(set(records), set(range(5)))
        for record in records.values():
            menu = record["mapping"].values()
            self.assertIn("seek", menu)
            jobs = [int(action[3:]) for action in menu if action.startswith("job")]
            self.assertTrue(jobs)
            self.assertTrue(all(j // 3 not in structure.ROUTINE for j in jobs))
            obs = json.loads(record["messages"][1]["content"])
            self.assertIn("3/3", obs["转岗进度"])

        resting, working = world["people"][:2]
        self.assertEqual(working["returned"], 4)
        self.assertIsNone(working["worker"])
        self.assertEqual(working["minutes"]["工作"], 60 * working["hours"])
        self.assertEqual(resting["job"], "本次休息")
        self.assertIsNone(resting["returned"])
        run_day(world, {0: "自营"})
        self.assertEqual(resting["returned"], 5)
        self.assertEqual(working["returned"], 4)

    def test_no_money_or_openings_then_real_employer_hires_next_day(self):
        world = town()
        for _ in range(3):
            run_day(world)
        boss, worker, sleeping, sick, away = world["people"]
        # Empty the fund too, to rule out an automatic dividend for the applicant.
        boss["cash"] += worker["cash"] + world["fund"]
        worker["cash"] = world["fund"] = 0
        boss.update(work=18, tool=40, basis=140)
        sleeping["sleep_left"] = 590
        sick["sick_until"] = 4
        away["away_until"] = 4
        records = run_day(world, {1: "求职"})
        self.assertEqual(set(records), {0, 1})
        self.assertEqual(set(records[1]["mapping"].values()), {"pass", "seek"})
        self.assertIsNone(worker["returned"])
        self.assertIsNone(worker["worker"])
        self.assertEqual(worker["hours"], 0)
        self.assertEqual(worker["paid"], 0)

        records = run_day(world, {0: "用现有设备", 1: "求职"})
        self.assertEqual(records[0]["result"][0], "crew")
        self.assertEqual(records[1]["result"][0], "seek")
        self.assertEqual(worker["worker"], boss["id"])
        self.assertIn(worker["id"], boss["staff"])
        self.assertGreater(worker["paid"], 0)
        self.assertEqual(worker["returned"], 5)
        self.assertEqual(boss["returned"], 5)
