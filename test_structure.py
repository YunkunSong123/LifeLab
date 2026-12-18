import unittest
from copy import deepcopy

from town.engine import advance, create, resident
from town.structure import ROUTINE


class StructuralTests(unittest.TestCase):
    def test_displaced_cannot_skip_training(self):
        w = create(
            18,
            settings={
                "event_rate": 0,
                "scenario": "automation",
                "shock_day": 2,
                "seats": 0,
            },
        )
        advance(w)
        p = w["people"][0]
        p.update(work=0, tomorrow_night=True)
        for _ in range(6):
            advance(w)
            self.assertEqual(p["hours"], 0)
            self.assertIsNone(p["returned"])
            self.assertEqual(p["training"], 0)
        self.assertIsNone(w["shock"])
        w["cfg"]["seats"] = 18
        for _ in range(25):
            advance(w)
            for q in w["people"]:
                if q["hours"] and q["worker"] is None:
                    self.assertNotIn(q["work"] // 3, ROUTINE)
        self.assertEqual(p["training"], 3)
        # Unlike the old fixed 40% draw, graduation does not create demand.
        w["market"]["demand"] = w["market"]["sold"] + 2 * len(w["people"])
        advance(w)
        self.assertIsNotNone(p["returned"])

    def test_sick_absence_and_care(self):
        w = create(8, settings={"event_rate": 0, "public_care": True, "sick_pay": 8})
        w["people"].append(resident(8, 0, [0]))
        parent = w["people"][0]
        parent["kids"].append(8)
        p = w["people"][1]
        p["sick_until"] = 1
        p["immune_until"] = 30
        parent["cash"] -= 8
        w["fund"] = 8
        advance(w)
        self.assertTrue(w["school_closed"])
        self.assertEqual(parent["care"], 4)
        self.assertEqual(p["support"], 8)
        self.assertEqual(p["hours"], 0)
        self.assertIsNone(p["meet"])
        advance(w)
        self.assertFalse(w["school_closed"])
        self.assertEqual(parent["care"], 0)

    def test_sick_leave_reserves_contract_capacity(self):
        w = create(100, 43, {"event_rate": 0, "scenario": "wave"})
        for _ in range(40):
            advance(w)
            for boss in w["people"]:
                reserved = sum(
                    bool(
                        p["sick"]
                        and p["contract"]
                        and p["contract"][0] == boss["id"]
                        and p["contract"][1] >= w["day"]
                    )
                    for p in w["people"]
                )
                self.assertLessEqual(reserved + len(boss["staff"]), 2)
        self.assertTrue(any(p.get("case_log") for p in w["people"]))

    def test_matched_counterfactual(self):
        a = create(24, settings={"event_rate": 0})
        b = deepcopy(a)
        b["cfg"].update(scenario="wave", shock_day=4)
        for _ in range(3):
            advance(a)
            advance(b)
            self.assertEqual(a["people"], b["people"])
        advance(a)
        advance(b)
        self.assertGreater(b["new_cases"], 0)
        self.assertEqual(a["new_cases"], 0)
