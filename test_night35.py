"""A cancelled midnight shift must restore the sleep that its booking displaced."""

import unittest
from copy import deepcopy

from town import engine, launch30


def booked_world(scenario="none"):
    settings = {
        **launch30.SETTINGS,
        "scenario": scenario,
        "shock_day": 1,
        "event_rate": 0,
    }
    world = engine.create(20, 210801, settings)
    for person in world["people"]:
        person.update(work=18, tomorrow_night=True, sleep_left=0)
    return world


class MidnightSleep(unittest.TestCase):
    def check_day(self, person, prior_debt=0):
        cursor = 0
        for start, end, *_ in person["plan"]:
            self.assertEqual(start, cursor)
            self.assertGreater(end, start)
            cursor = end
        self.assertEqual(cursor, 1440)
        self.assertEqual(sum(person["minutes"].values()), 1440)
        slept = person["minutes"]["睡眠"]
        self.assertEqual(person["debt"], max(0, prior_debt + 480 - slept))

    def test_real_booking_runs_or_returns_to_sleep_across_midnight(self):
        world = engine.create(20, 42, {**launch30.SETTINGS, "event_rate": 0})
        engine.advance(world)
        bookings = {p["id"]: p["debt"] for p in world["people"] if p["tomorrow_night"]}
        self.assertTrue(bookings)
        for actor in bookings:
            self.assertEqual(world["people"][actor]["sleep_left"], 0)
        shortage = deepcopy(world)
        shortage["cfg"].update(scenario="resources", shock_day=2)
        engine.advance(world)
        engine.advance(shortage)
        for actor, debt in bookings.items():
            worker = world["people"][actor]
            self.assertTrue(worker["night"])
            self.assertEqual(worker["plan"][0][:3], [0, 240, "夜间自营"])
            self.assertEqual(worker["plan"][1][4], "睡眠")
            self.assertEqual(worker["minutes"]["工作"], 240)
            self.check_day(worker, debt)
            cancelled = shortage["people"][actor]
            self.assertFalse(cancelled["night"])
            self.assertEqual(cancelled["plan"][0][:3], [0, 480, "睡眠"])
            self.check_day(cancelled, debt)

    def test_sick_leave_preserves_recovery_and_sleep_debt(self):
        world = booked_world()
        p = world["people"][0]
        p.update(restUntil=1, debt=120, awakeDays=2, severeDebt=400)
        engine.advance(world)
        self.assertFalse(p["night"])
        self.assertEqual(p["plan"][0][:3], [0, 510, "睡眠"])
        self.assertNotIn("工作", p["minutes"])
        self.assertEqual(p["awakeDays"], 0)
        self.assertEqual(p["severeDebt"], max(0, 760 - p["minutes"]["睡眠"]))
        self.assertNotIn("fatal26", p)
        self.check_day(p, 120)

    def test_departure_retirement_and_job_closure_clear_booking_early(self):
        for scenario in ("population", "automation"):
            with self.subTest(scenario=scenario):
                world = booked_world(scenario)
                if scenario == "population":
                    world["people"][0]["born"] = -61 * world["cfg"]["year"]
                else:
                    world["people"][0]["work"] = 0
                engine.advance(world)
                cancelled = [p for p in world["people"] if not p["night"]]
                if scenario == "population":
                    self.assertTrue(any(p.get("pensioner") for p in cancelled))
                    self.assertTrue(any(p.get("away") for p in cancelled))
                else:
                    self.assertEqual(cancelled[0]["displaced"], 1)
                for person in cancelled:
                    self.assertEqual(person["plan"][0][:3], [0, 480, "睡眠"])
                    self.check_day(person)

    def test_care_after_midnight_sleep_and_ordinary_morning(self):
        world = booked_world()
        world["cfg"]["care"] = 0
        parent, worker = world["people"][:2]
        parent.update(kids=[20, 21])
        worker.update(tomorrow_night=False, sleep_left=420)
        for child in parent["kids"]:
            world["people"].append(engine.resident(child, 0, [parent["id"]]))
        engine.advance(world)
        self.assertEqual(parent["plan"][0][:3], [0, 480, "睡眠"])
        self.assertEqual(parent["minutes"]["照护"], 480)
        self.assertEqual(worker["plan"][0][:3], [0, 420, "睡眠"])
        self.assertFalse(worker["night"])
        self.check_day(parent)
        self.check_day(worker)

    def test_no_duplicate_sleep_or_change_to_legacy_schedule(self):
        world = booked_world("resources")
        legacy = deepcopy(world)
        legacy["cfg"]["social30"] = False
        world["people"][0]["sleep_left"] = 330
        engine.advance(world)
        engine.advance(legacy)
        self.assertEqual(world["people"][0]["plan"][0][:3], [0, 330, "睡眠"])
        self.assertNotEqual(world["people"][0]["plan"][1][4], "睡眠")
        self.assertNotEqual(legacy["people"][0]["plan"][0][4], "睡眠")
