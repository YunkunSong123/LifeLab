import random
import unittest
from copy import deepcopy

from town.engine import advance, create, employment, money, stats
from town.server import Archive


class Equality(unittest.TestCase):
    def test_initial_conditions(self):
        w = create()

        def properties(p):
            return {k: v for k, v in p.items() if k not in ("id", "name")}

        self.assertTrue(
            all(properties(p) == properties(w["people"][0]) for p in w["people"])
        )
        self.assertEqual(stats(w)["gini"], 0)
        self.assertEqual(w["total"], 10000)
        self.assertFalse(
            any(p["links"] or p["work"] is not None or p["tool"] for p in w["people"])
        )

    def test_no_employer_without_investment(self):
        w = create(30, 42, {"capital": 500})
        advance(w)
        self.assertFalse(any(p["staff"] or p["tool"] for p in w["people"]))
        self.assertEqual(w["history"][0]["owners"], 0)

    def test_contract_survives_hiring_freeze(self):
        w = create(8)
        w.update(day=2, slots=0)
        boss, p = w["people"][:2]
        boss.update(work=0, tool=30, stock=4)
        p["contract"] = [0, 14, 12]
        r = random.Random(1)
        adults = money(w, w["people"], r)
        employment(w, adults, r)
        self.assertEqual(p["worker"], 0)
        self.assertEqual(boss["staff"], [1])
        self.assertEqual(p["paid"], 12)

    def test_no_hiring_and_minute_budget(self):
        w = create(24, 7, {"hiring": False, "year": 12})
        for _ in range(150):
            advance(w)
            self.assertEqual(stats(w)["contracts"], 0)
            for p in w["people"]:
                if p["plan"]:
                    birth = p["born"] == w["day"]
                    self.assertEqual(p["plan"][0][0], 1200 if birth else 0)
                    self.assertEqual(
                        sum(t[1] - t[0] for t in p["plan"]), 240 if birth else 1440
                    )
                    self.assertTrue(all(t[1] > t[0] for t in p["plan"]))

    def test_replay(self):
        w = create(20)
        for _ in range(30):
            advance(w)
        other = deepcopy(w)
        for _ in range(10):
            advance(w)
            advance(other)
        self.assertEqual(other, w)

    def test_generation(self):
        w = create(32, 42, {"year": 12})
        for _ in range(760):
            advance(w)
        self.assertGreater(w["deaths"], 0)
        self.assertTrue(any(p["age"] >= 18 and p["parents"] for p in w["people"]))
        self.assertEqual(sum(p["cash"] for p in w["people"]) + w["fund"], 3200)

    def test_isolated_fork(self):
        a = Archive(":memory:")
        self.addCleanup(a.db.close)
        a.step(1, 0, 10)
        s = a.get(1, 5)
        v = a.view({"action": "fork", "id": 1, "day": 5, "cfg": {"hiring": False}})
        a.step(v["id"], 5, 5)
        self.assertEqual(a.get(1, 5), s)
        self.assertEqual(a.last(1), 10)
        self.assertFalse(a.get(v["id"], 10)["cfg"]["hiring"])
        with self.assertRaises(ValueError):
            a.step(1, 4, 2)
        self.assertTrue(a.export(1).decode("utf-8-sig").startswith("day,"))
