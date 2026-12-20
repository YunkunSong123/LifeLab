import unittest

from town import economy, engine, industry, institutions, markets42


def market(orders, *, balanced=True, funds=100):
    w = engine.create(
        40, 42, {"survival26": True, "living27": True, "balance42": balanced}
    )
    w.update(
        day=2,
        market={"sold": 0, "supply": 0, "ownUse": 0, "waste": 0},
        serviceOrders=orders,
        filledOrders=0,
    )
    for p in w["people"]:
        p.update(
            sales=0,
            hours=0,
            care=0,
            food=0,
            pantry=2,
            ordering=True,
            sick=False,
            impulse=0,
            bed=0,
            strain=0,
            meals=2,
            study=0,
            pendingServiceReceipt=None,
        )
    engine.transfer(w, w["people"][-1], None, funds, "测试资金")
    w["ledger"] = []
    industry.start(w)
    industry.supply(w)
    return w


def checkout(w):
    industry.shop(w, w["people"])
    industry.audit(w)


class Markets42Tests(unittest.TestCase):
    def test_promised_last_portion_cannot_be_publicly_or_privately_processed(self):
        for paid in (False, True):
            w = market({"餐饮": [[5, 1]]})
            p = w["people"][0]
            p.update(pantry=1, meals=1, missed_meals=1, cash=8)
            if paid:
                p["shopping"] = "外卖"
            w["pledges30"] = [{"actor": 0, "peer": 1, "action": "pledgeMeal", "due": 2}]
            self.assertFalse(markets42.can_cook(w, p))
            checkout(w)
            self.assertEqual((p["impulse"], w["industry"]["餐饮"]["unused"]), (0, 1))
            p["food"] = 1
            self.assertTrue(markets42.can_cook(w, p))

    def test_partial_strain_cannot_prevent_tomorrows_illness(self):
        w = market({"零售": [[5, 1]]})
        p = w["people"][0]
        p.update(cash=0, strain=0.25)
        checkout(w)
        self.assertEqual(p["strain"], 0)
        w["support42"]["orders"][0][-1] = -0.75
        with self.assertRaisesRegex(ValueError, "帮扶"):
            industry.audit(w)

    def test_real_units_single_payment_and_effects(self):
        w = market({s: [[5, 2]] for s in markets42.SUPPORT})
        a, b, c, d = w["people"][:4]
        a.update(cash=16, debt=120)
        b.update(cash=10, energy=40, sick=True, bed=12)
        c.update(cash=8, strain=1)
        d.update(cash=5, meals=1, missed_meals=1)
        checkout(w)
        self.assertCountEqual(
            w["benefits"], [["制造", 0], ["照护", 1], ["零售", 2], ["餐饮", 3]]
        )
        self.assertEqual(
            (a["bed"], b["energy"], c["strain"], d["impulse"]), (90, 50, 0, 5)
        )
        self.assertEqual((d["pantry"], d["food"], d["meals"]), (2, 0, 1))
        self.assertEqual([p["cash"] for p in (a, b, c, d)], [16, 10, 8, 5])
        self.assertEqual((w["fund"], w["people"][5]["sales"]), (64, 36))
        self.assertEqual(w["support42"]["spent"], 36)
        for sector in markets42.SUPPORT:
            row = w["industry"][sector]
            self.assertEqual((row["public"], row["private"], row["unused"]), (1, 0, 1))
        w["support42"]["orders"][0][-1] += 1
        with self.assertRaisesRegex(ValueError, "帮扶"):
            industry.audit(w)

    def test_limit_and_reserve(self):
        w = market({"制造": [[8, 10]]})
        for p in w["people"][:5]:
            p.update(cash=1, debt=130)
        checkout(w)
        self.assertEqual((w["support42"]["budget"], w["support42"]["spent"]), (40, 36))
        self.assertEqual(len(w["benefits"]), 2)
        w = market({"制造": [[8, 1]]}, funds=78)
        w["subsidy"] = 12
        w["people"][0].update(cash=0, debt=130, pantry=0)
        checkout(w)
        self.assertEqual(w["support42"]["reserve"], 40 + 9 + 12)
        self.assertEqual(w["benefits"], [])
        self.assertEqual(w["fund"], 78)

    def test_no_need_no_ingredients_no_self_payment_or_ineligible_recipient(self):
        w = market({"制造": [[0, 1]], "餐饮": [[7, 4]], "零售": [[7, 1]]})
        p = w["people"]
        p[0].update(cash=5, debt=150)
        p[1].update(cash=0, pantry=0, meals=0, missed_meals=3)
        p[2].update(cash=0, age=9, strain=1)
        p[3].update(cash=0, away=True, strain=1)
        p[4].update(cash=0, alive=False, strain=1)
        p[5].update(cash=0, bed=5, debt=200)
        p[6].update(cash=0)
        checkout(w)
        self.assertFalse(w["benefits"])
        self.assertEqual(w["fund"], 100)

    def test_care_requires_illness_or_exhaustion_and_excludes_absent_providers(self):
        w = market({})
        a, b, c, d, e = w["people"][:5]
        a.update(energy=24, minutes={"工作": 360})
        b.update(energy=45, strain=1)
        c.update(energy=70, sick=True)
        d.update(cash=0, energy=80)
        e.update(away=True)
        w["serviceOrders"] = {"照护": [[4, 1], [6, 2]]}
        industry.supply(w)
        checkout(w)
        self.assertEqual(w["benefits"], [["照护", 0]])
        self.assertEqual(w["industry"]["照护"]["unused"], 1)
        self.assertEqual((a["energy"], b["energy"], e["sales"]), (34, 45, 0))

    def test_voluntary_purchase_first_and_no_duplicated_support(self):
        w = market({"零售": [[5, 4]], "照护": [[5, 3]], "技术": [[5, 1]]})
        a, b, c = w["people"][:3]
        a.update(cash=9, shopping="日用品", strain=2, energy=35)
        b.update(cash=0, care=2, energy=25)
        c.update(cash=9, shopping="提效服务", strain=1)
        checkout(w)
        self.assertEqual((a["strain"], a["cash"], a["energy"]), (1, 4, 35))
        self.assertEqual((c["strain"], c["cash"], c["techCredit"]), (1, 1, True))
        self.assertEqual(w["benefits"], [["照护", 1]])
        self.assertEqual(b["energy"], 35)
        self.assertEqual(w["industry"]["零售"]["requests42"], 1)

    def test_zero_supply_does_not_inflate_historical_rate_and_legacy_is_stable(self):
        for flag in (False, True):
            w = market({"制造": [[5, 1]]}, balanced=flag)
            w["people"][0].update(cash=2, debt=200)
            w["fillRates"] = {"照护": 0.2}
            checkout(w)
            self.assertEqual(w["fillRates"]["照护"], 0.2 if flag else 0.4)
            self.assertEqual("support42" in w, flag)
            self.assertEqual("requests42" in w["industry"]["制造"], flag)
            self.assertEqual(w["industry"]["制造"]["public"], int(flag))

    def test_course_uses_one_supplier_and_keeps_public_floor(self):
        w = market({"教育": [[5, 2]]}, funds=50)
        w["regimes"] = {"reform": {}}
        candidates = w["people"][:2]
        for p in candidates:
            p.update(shopping="技能课", cash=0)
        checkout(w)
        winner, other = sorted(candidates, key=lambda p: -p["study"])
        self.assertEqual(winner["purchases"], [[2, "技能课", 0]])
        self.assertEqual(winner["freeCourse42"], 2)
        self.assertEqual(other["pendingServiceReceipt"], "公共预算不足")
        self.assertEqual((winner["cash"], other["cash"], other["study"]), (0, 0, 0))
        self.assertEqual(w["benefits"], [["教育", winner["id"]]])
        self.assertEqual(w["ledger"], [[None, 5, 10, "免费技能课"]])
        self.assertEqual(w["fund"], 40)
        self.assertEqual(w["industry"]["教育"]["unused"], 1)
        self.assertEqual(w["industry"]["教育"]["requests42"], 2)

    def test_course_cannot_purchase_own_or_missing_stock(self):
        w = market({"教育": [[0, 1]]})
        w["regimes"] = {"reform": {}}
        p = w["people"][0]
        p["shopping"] = "技能课"
        checkout(w)
        self.assertEqual((w["fund"], p["cash"], p["study"]), (100, 100, 0))
        self.assertEqual(p["pendingServiceReceipt"], "无可用服务")
        self.assertFalse(w["benefits"])

    def test_private_course_uses_existing_price_before_reform(self):
        w = market({"教育": [[5, 1]]})
        p = w["people"][0]
        p["shopping"] = "技能课"
        checkout(w)
        self.assertEqual(w["ledger"], [[0, 5, 10, "技能课"]])
        self.assertEqual(p["purchases"], [[2, "技能课", 10]])
        self.assertNotIn("freeCourse42", p)
        self.assertFalse(w["benefits"])


class MaterialCarryTests(unittest.TestCase):
    def test_only_new_inputs_survive_one_night(self):
        w = {
            "day": 2,
            "rationed": True,
            "regimes": {"resources": {"start": 1}},
            "materials": 15,
            "rawUsed42": 4,
            "rawCarry42": 6,
        }
        institutions.carry_materials(w)
        self.assertEqual((w["rawCarry42"], w["rawExpired42"]), (9, 2))
        w.update(day=3, materials=17, rawUsed42=12)
        institutions.carry_materials(w)
        self.assertEqual((w["rawCarry42"], w["rawExpired42"]), (5, 0))
        w.update(day=4, materials=13, rawUsed42=2, rationed=False)
        institutions.carry_materials(w)
        self.assertEqual((w["rawCarry42"], w["rawExpired42"]), (0, 11))
        w.update(rawUsed42=14)
        with self.assertRaisesRegex(ValueError, "不守恒"):
            institutions.carry_materials(w)

    def test_only_funded_output_uses_materials_regardless_of_finishing_order(self):
        results = []
        for sequence in ((0, 1), (1, 0)):
            w = market({})
            w.update(
                materials=6,
                rawUsed42=0,
                rawCarry42=0,
                rawLost=0,
                rationed=True,
                regimes={"resources": {"start": 1}},
            )
            farm, shop = w["people"][:2]
            farm.update(work=18, raw=3, cash=4, rawLost=0)
            shop.update(work=0, raw=3, rawLost=0)
            for i in sequence:
                p = w["people"][i]
                units = institutions.inputs(w, p, p, 4)
                economy.record_production(w, p, p, units, engine.transfer)
            self.assertEqual(w["rawUsed42"], 4)
            self.assertEqual((farm["stock"], shop["input_cost"]), (1, 3))
            institutions.carry_materials(w)
            results.append(w["rawCarry42"])
        self.assertEqual(results, [2, 2])

    def test_full_outage_balances_fresh_draw_and_carry(self):
        cfg = {
            "survival26": True,
            "living27": True,
            "crisis29": True,
            "weighted29": True,
            "balance42": True,
            "scenario": "resources",
            "shock_day": 1,
            "event_rate": 0,
        }
        w = engine.create(20, 210801, cfg)
        previous = carry = used = 0
        for day in range(1, 16):
            engine.advance(w)
            expected = min(previous - used, previous - carry) if day <= 14 else 0
            self.assertEqual(w["rawCarry42"], expected)
            self.assertEqual(w["rawExpired42"] + expected + used, previous)
            fresh = 17 + 10 * (day <= 4) if day <= 14 else 0
            self.assertEqual(w["materials"], fresh + expected)
            self.assertEqual(w["reserve"], max(0, 40 - day * 10))
            if day <= 14:
                self.assertEqual(
                    w["rawUsed42"], sum(p["units"] for p in w["people"] if p["alive"])
                )
            previous, carry, used = w["materials"], expected, w["rawUsed42"]
