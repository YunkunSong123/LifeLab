"""Exercise the actual menu, leisure timeline, service settlement and audit together."""

import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

from town import audit30, clockwork, daily40, engine, launch40, policy, session33

PLAN = {"models": [{"model": f"offline-{i}"} for i in range(5)]}


def trial_day(world, select=True):
    def send(key, route, messages):
        _, _, actor, slot, phase, *_ = key.split("/")
        if phase == "confirm":
            return policy.encode({"decision": "撤回"})
        if slot == "social":
            return policy.encode({"action": "本次不参与"})
        obs = json.loads(messages[1]["content"])
        options = obs["可选顶层字段及合法值"]
        title = "不补食材" if slot == "market" else "本次不参与"
        chosen = next(x for x in obs["选项"] if x["行动"].startswith(title))
        action = {"pick": chosen["编号"]}
        if select and "leisure" in options:
            action["leisure"] = "阅读" if int(actor) % 2 else "自学"
            if select == "decline":
                action["leisure"] = "不指定"
        if slot == "market" and "演出" in options.get("extra", []):
            action["extra"] = "演出"
        return policy.encode(action)

    with ThreadPoolExecutor(2) as pool:
        session = session33.ContinuingSession(world, PLAN, pool, send)
        engine.advance(world, decisions=session)
    counts, errors = audit30.check_day(world, session.log)
    if errors:
        raise AssertionError(errors)
    return session.log, counts


class DailyTests(unittest.TestCase):
    def setUp(self):
        self.world = engine.create(5, 210801, dict(launch40.SETTINGS, event_rate=0))
        for p in self.world["people"]:
            p.update(saved_food=9, sleep_left=420, social_need=100)
        self.world["serviceOrders"] = {"文化": [[4, 1]]}

    def test_ticket_is_exclusive_and_requires_actual_watch_time(self):
        log, counts = trial_day(self.world)
        self.assertEqual(counts["演出完整观看"], 1)
        tickets = [x for x in self.world["ledger"] if x[-1] == "演出"]
        self.assertEqual(len(tickets), 1)
        actor, provider, amount, _ = tickets[0]
        self.assertEqual((provider, amount), (4, 5))
        person = self.world["people"][actor]
        receipt = log[f"210801/1/{actor}/market"]["receipt"]
        self.assertEqual(receipt["观看分钟"], 60)
        self.assertIn([1200, 1260, "演出", 2, "休闲"], person["plan"])
        self.assertFalse(
            any(a <= 1230 < b and name != "演出" for a, b, name, _, _ in person["plan"])
        )
        self.assertEqual(sum(person["minutes"].values()), 1440)
        for row in log.values():
            if row["receipt"].get("加购结果") == "无可用服务":
                self.assertEqual(row["receipt"]["服务支出"], 0)
                self.assertEqual(row["receipt"]["观看分钟"], 0)
        changed = deepcopy(self.world)
        for block in changed["people"][actor]["plan"]:
            if block[2] == "演出":
                block[1] -= 30
        _, problems = audit30.check_day(changed, log)
        self.assertEqual(problems["演出消费与时间不符"], 1)

    def test_single_explicit_choice_on_work_or_market_even_if_work_is_declined(self):
        self.world["people"][0]["sleep_left"] = 570
        log, counts = trial_day(self.world)
        self.assertEqual(counts["个人活动可选"], 5)
        self.assertEqual(counts["个人活动指定"], 5)
        self.assertEqual(counts["个人活动完成"], 5)
        for p in self.world["people"]:
            stated = p["leisure40"]
            self.assertEqual(stated["slot"], "market" if p["id"] == 0 else "work")
            self.assertIn(stated["minutes"], (30, 60))
            self.assertEqual(len([r for r in p["decisions"] if r[3] == "个人休闲"]), 1)
        modified = deepcopy(self.world)
        modified["people"][1]["leisure40"]["choice"] = "游戏"
        self.assertTrue(audit30.check_day(modified, log)[1])
        _, counts = trial_day(self.world, select=False)
        self.assertEqual(counts["个人活动未填写"], 5)
        self.assertEqual(counts["个人活动指定"], 0)
        self.assertEqual(counts["个人活动完成"], 0)
        self.assertEqual(counts["演出完整观看"], 0)

    def test_explicit_decline_is_distinct_from_omission(self):
        log, counts = trial_day(self.world, select="decline")
        self.assertEqual(counts["个人活动明确不指定"], 5)
        self.assertEqual(counts["个人活动未填写"], 0)
        self.assertEqual(counts["个人活动指定"], 0)
        self.assertEqual(counts["个人活动完成"], 0)
        self.assertEqual(
            log["210801/1/1/work"]["receipt"]["个人休闲"],
            {"指定": "不指定", "实际分钟": 0},
        )

    def test_show_benefit_requires_full_session(self):
        p = {
            "plan": [[1200, 1260, "演出", 2, "休闲"]],
            "show40": True,
            "impulse": 0,
            "queue": [],
        }
        with self.assertRaises(ValueError):
            clockwork.finish(self.world, deepcopy(p), 1230, None)
        clockwork.finish(self.world, p, 1260, None)
        self.assertEqual(p["impulse"], 8)
        with self.assertRaises(ValueError):
            clockwork.finish(self.world, p, 1260, None)

    def test_short_slot_and_no_room_before_bed(self):
        p = self.world["people"][0]
        p.update(
            busy=1050,
            bedtime=1290,
            decisions=[],
            plan=[],
            leisure40={"choice": "游戏", "slot": "work", "minutes": 0, "start": None},
        )
        self.assertTrue(daily40.schedule(p, 1050, clockwork.choose, clockwork.start))
        self.assertEqual(p["busy"], 1080)
        self.assertFalse(daily40.schedule(p, 1080, clockwork.choose, clockwork.start))
        p["leisure40"].update(start=None, minutes=0)
        p["busy"] = 1280
        self.assertFalse(daily40.schedule(p, 1280, clockwork.choose, clockwork.start))
        self.assertEqual(p["leisure40"]["minutes"], 0)
