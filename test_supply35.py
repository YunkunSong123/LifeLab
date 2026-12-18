"""The temporary raw-material quota covers the people who actually eat in town."""

import unittest

from town import engine, launch30


def shortage(social30=True):
    settings = {
        **launch30.SETTINGS,
        "social30": social30,
        "scenario": "resources",
        "shock_day": 1,
        "event_rate": 0,
    }
    world = engine.create(20, 210801, settings)
    for i in range(4):
        child = engine.resident(20 + i, 0, [i])
        world["people"][i]["kids"].append(child["id"])
        world["people"].append(child)
    world["people"][18]["away_until"] = 2
    world["people"][19]["fatal26"] = "饥饿"
    return world


class EmergencyMaterials(unittest.TestCase):
    def test_children_count_but_absent_and_deceased_residents_do_not(self):
        world = shortage()
        # 18 adults + 4 children. The returning adult on day 3 increases daily
        # deliveries, but cannot replenish the original 44 units of reserves.
        for day, delivery, draw, left in (
            (1, 18, 11, 33),
            (2, 18, 11, 22),
            (3, 19, 11, 11),
            (4, 19, 11, 0),
            (5, 19, 0, 0),
        ):
            engine.advance(world)
            self.assertTrue(world["rationed"])
            self.assertEqual(world["people"][18]["away"], day <= 2)
            self.assertFalse(world["people"][19]["alive"])
            self.assertEqual(world["materials"], delivery + draw)
            self.assertEqual(world["reserve"], left)
        while world["day"] < 15:
            engine.advance(world)
        self.assertFalse(world["rationed"])
        self.assertEqual(world["materials"], 0)
        self.assertEqual(world["reserve"], 0)
        self.assertEqual(world["rawLost"], 0)

    def test_legacy_replay_uses_adult_count(self):
        world = shortage(social30=False)
        engine.advance(world)
        # All 19 surviving adults count under the old protocol.
        self.assertEqual(world["materials"], 16 + 9)
        self.assertEqual(world["reserve"], 38 - 9)

    def test_full_adult_town_has_unchanged_quota(self):
        settings = {**launch30.SETTINGS, "scenario": "resources", "shock_day": 1}
        world = engine.create(100, 210801, settings)
        engine.advance(world)
        self.assertEqual(world["materials"], 83 + 50)
        self.assertEqual(world["reserve"], 200 - 50)
