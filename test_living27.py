import random
import unittest
from concurrent.futures import ThreadPoolExecutor

from town import admit21, engine, launch21, living27, structure, survival26


class LivingTests(unittest.TestCase):
    def setUp(self):
        self.w = engine.create(10, 27, {"survival26": True, "living27": True})
        self.w["day"] = 1
        self.p = self.w["people"][0]

    def test_shelter_and_repayment(self):
        p = self.p
        engine.transfer(self.w, p, None, 100, "测试")
        for _ in range(3):
            living27.rent(self.w, p, 3)
        self.assertTrue(p["shelter"])
        self.assertEqual(p["sleepQuality"], 0.7)
        engine.transfer(self.w, None, p, 35, "测试")
        for _ in range(3):
            living27.rent(self.w, p, 3)
        self.assertFalse(p["shelter"])
        self.assertEqual(p["sleepQuality"], 1)
        self.assertEqual(p["cash"], 23)
        p["minutes"]["通勤"] = 30
        living27.rent(self.w, p, 3)
        self.assertEqual(p["cash"], 19)

    def test_no_passive_rebate(self):
        p = self.p
        engine.transfer(self.w, p, None, 100, "测试")
        p["saved_food"] = 0
        worker = self.w["people"][1]
        worker["minutes"]["工作"] = 480
        living27.distribute(self.w, self.w["people"])
        self.assertEqual(p["cash"], 9)
        self.assertEqual(self.w["people"][2]["cash"], 100)
        self.assertEqual(worker["cash"], 127)
        self.assertEqual(self.w["fund"], 64)

    def test_exhaustion_is_not_contagious(self):
        p = self.p
        p.update(sick=True, incubating=False, restUntil=1, partner=1)
        for q in self.w["people"][1:]:
            q.update(sick=False, incubating=False)
        structure.contacts(self.w, self.w["people"])
        self.assertFalse(self.w["people"][1].get("exposure"))
        p.update(sick_until=4, strain=5)
        living27.treat(self.w, p)
        self.assertEqual((p["sick_until"], p["strain"]), (3, 3))

    def test_public_medical_receipt(self):
        w = self.w
        patient = self.p
        patient.update(sick_until=3, strain=3)
        provider = w["people"][1]
        provider["sales"] = 0
        engine.transfer(w, patient, None, 30, "测试")
        w["services"] = {"医疗": [1]}
        w["industry"] = {"医疗": {"public": 0}}
        living27.public_orders(w, [patient], random.Random(1))
        self.assertEqual(patient["sick_until"], 2)
        self.assertEqual(w["benefits"], [["医疗", 0]])
        self.assertEqual(w["fund"], 21)
        self.assertEqual(provider["sales"], 9)

    def test_fiscal_control(self):
        w = self.w
        w["cfg"]["equalRebate27"] = True
        engine.transfer(w, self.p, None, 100, "测试")
        living27.distribute(w, w["people"])
        self.assertEqual(self.p["cash"], 6)
        self.assertEqual(w["people"][1]["cash"], 106)
        self.assertEqual(w["fund"], 40)

    def test_decisions_and_receipts(self):
        w = self.w
        w["day"] = 0
        self.p["sick_until"] = 3
        plan = admit21.plan21()
        routes = {r["model"]: r for r in plan["models"]}

        def send(key, model, messages):
            return launch21.simulated(routes[model], {"messages": messages})["raw"]

        with ThreadPoolExecutor(4) as pool:
            session = survival26.SurvivalSession(w, plan, pool, send)
            engine.advance(w, decisions=session)
            entry = session.log["27/1/0/market"]
            self.assertIn("居住健康", entry["messages"][1]["content"])
            self.assertIn("申请份数", entry["receipt"])
