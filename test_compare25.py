import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from town import (
    admit21,
    batch21,
    compare25,
    engine,
    industry,
    launch21,
    meter21,
    monitor22,
    report25,
    work25,
)
from town.policy import fingerprint


class InformationTest(unittest.TestCase):
    def test_enhanced_start_is_explicit_and_resumable(self):
        with patch("sys.argv", ["launch21", "formal", "--work-info", "--budget", "20"]):
            with self.assertRaisesRegex(ValueError, "启动标志"):
                launch21.main()
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(launch21.STAGES, formal=([25801, 25802], 2)),
        ):
            spec = launch21.informed_spec(self.plan)
            journal = meter21.Journal(Path(folder) / "check.sqlite", spec)
            try:
                meter = meter21.Meter(journal, self.plan, 5, launch21.simulated, True)
                launch21.simulate("formal", self.plan, journal, meter, work_info=True)
                fee = meter.spent
                launch21.simulate("formal", self.plan, journal, meter, work_info=True)
                self.assertEqual(meter.spent, fee)
                for arm in (1, 2):
                    w, log = compare25.frame(journal.db, arm, 2)
                    self.assertEqual(w["seed"], 25800 + arm)
                    self.assertTrue(
                        any(
                            "昨日市场" in v["messages"][1]["content"]
                            for v in log.values()
                        )
                    )
            finally:
                journal.db.close()

    @classmethod
    def setUpClass(cls):
        cls.plan = admit21.plan21()

    def test_output_and_sales(self):
        self.assertEqual(
            work25.describe("job18", 9),
            {
                "产出": "食材",
                "每批份数": 4,
                "一批投入": 16,
                "一批按标价全售毛利": 20,
                "一批未售当期收支": -16,
            },
        )
        for job, sector in enumerate(industry.SECTORS):
            data = work25.describe("job" + str(job), 15)
            if sector == "农业":
                self.assertEqual(data["一批按标价全售毛利"], 44)
            else:
                self.assertEqual(data["产出"], sector + "服务")
                self.assertEqual(
                    data["一批按标价全售毛利"], industry.PRICES[sector] - 1
                )
        self.assertEqual(work25.describe("job3", 9)["产出"], "餐饮服务")

    def test_frozen_yesterday(self):
        w = engine.create(100, compare25.SEED)
        self.assertIsNone(work25.bulletin(w))
        engine.advance(w)
        yesterday = work25.bulletin(w)
        self.assertEqual(yesterday["食材"]["单价"], w["market"]["price"])
        self.assertNotIn("people", yesterday)
        w["industry"].clear()
        w["market"]["price"] = 999
        self.assertNotEqual(yesterday["食材"]["单价"], 999)
        self.assertEqual(len(yesterday["服务"]), len(industry.PRICES))
        w["minute"] = 540
        with self.assertRaises(ValueError):
            work25.bulletin(w)
        with self.assertRaises(ValueError):
            work25.inform(None, w, {}, yesterday)

    def test_messages_and_settlement(self):
        a = engine.create(100, compare25.SEED)
        b = deepcopy(a)

        def send(key, model, messages):
            return launch21.simulated({"model": model}, {"messages": messages})["raw"]

        with ThreadPoolExecutor(6) as pool:
            for day in (1, 2):
                prior = work25.bulletin(b)
                s0 = batch21.Session(100, compare25.SEED, self.plan, pool, send)
                s1 = work25.InformedSession(b, self.plan, pool, send)
                engine.advance(a, decisions=s0)
                engine.advance(b, decisions=s1)
                self.assertEqual(fingerprint(a), fingerprint(b))
                self.assertEqual(set(s0.log), set(s1.log))
                for key, row in s1.log.items():
                    ref = s0.log[key]
                    if not key.endswith("/work"):
                        self.assertEqual(ref, row)
                        continue
                    self.assertEqual(ref["mapping"], row["mapping"])
                    self.assertEqual(ref["messages"][0], row["messages"][0])
                    obs = json.loads(row["messages"][1]["content"])
                    baseline = json.loads(ref["messages"][1]["content"])
                    for item in obs["选项"]:
                        self.assertIn("结算说明", item)
                        item.pop("结算说明")
                    self.assertEqual(obs["选项"], baseline["选项"])
                    if day == 1:
                        self.assertNotIn("昨日实际用餐次数", obs)
                        self.assertIsInstance(obs["昨日市场"], str)
                    else:
                        self.assertEqual(obs["昨日市场"]["食材"], prior["食材"])
                        self.assertEqual(
                            obs["昨日实际用餐次数"],
                            b["people"][int(key.split("/")[2])]["personal"][-2][-1],
                        )
                        self.assertNotIn("缺餐数", obs["上日生活记录"])

    def test_two_namespaces_and_same_day_monitor(self):
        spec = compare25.specification(self.plan, False)
        with tempfile.TemporaryDirectory() as directory:
            j = meter21.Journal(Path(directory) / "compare.sqlite", spec)
            try:
                meter = meter21.Meter(j, self.plan, 5, launch21.simulated, True)
                with ThreadPoolExecutor(8) as pool:
                    for arm in (1, 2):
                        w = engine.create(100, compare25.SEED)
                        j.checkpoint(arm, w, {}, {})
                        for _ in range(2 if arm == 1 else 1):
                            log = compare25.advance(w, arm, self.plan, pool, meter)
                            j.checkpoint(arm, w, log, {})
                            counts, _ = report25.town_day(
                                w, log, spec["assignments"][str(compare25.SEED)]
                            )
                            self.assertEqual(counts["居民日"], 100)
                            self.assertEqual(counts["决策窗口"], len(log))
                            self.assertEqual(
                                counts["零餐人日"],
                                sum(p["meals"] == 0 for p in w["people"]),
                            )
                snap = monitor22.snapshot(j.db, 1)
                self.assertEqual(snap["day"], 2)
                self.assertEqual(snap["paired"]["day"], 1)
                left, right = snap["paired"]["rows"]
                self.assertEqual(left[1:], right[1:])
                self.assertNotIn("paired", monitor22.snapshot(j.db, 1, 0))
                self.assertEqual(
                    j.db.execute(
                        "SELECT count(distinct substr(k,1,1)) FROM calls"
                    ).fetchone()[0],
                    2,
                )
            finally:
                j.db.close()

    def test_no_order_never_assumed_when_no_opportunity(self):
        w = {
            "day": 1,
            "seed": 123,
            "people": [dict(id=0, alive=True, meals=0, minutes={})],
        }
        c = report25.census(w, {}, ["m"])["m"]
        self.assertEqual(c["零餐·无晚市窗口"], 1)
        self.assertEqual(c["零餐·未申请食材"], 0)
        self.assertIsNone(report25.rates(c)["主动不参与比例"])

    def test_zero_order_needs_a_feasible_alternative(self):
        world = {
            "day": 1,
            "seed": 1,
            "people": [dict(id=0, alive=True, meals=0, minutes={})],
        }
        row = dict(
            route="m",
            status="valid",
            attempts=[{}],
            result=["0", ""],
            receipt={"申请份数": 0},
            mapping={"542": "0", "619": "pass"},
        )
        for available in (0, 1):
            if available:
                row["mapping"]["181"] = "1"
            c = report25.census(world, {"1/1/0/market": row}, ["m"])["m"]
            self.assertEqual(c["零餐且明确选零份"], 1)
            self.assertEqual(c["零餐且有食材选项但未申请"], available)
            self.assertEqual(c["零餐·申请但未取得"], 0)

    def test_missing_or_failed_window_is_not_deliberate(self):
        w = {
            "day": 1,
            "seed": 123,
            "people": [dict(id=0, alive=True, meals=0, minutes={})],
        }
        missed = {
            "route": "m",
            "status": "fallback",
            "attempts": [{}, {}],
            "result": ["pass", ""],
        }
        log = {"123/1/0/work": missed, "123/1/0/market": missed}
        c = report25.census(w, log, ["m"])["m"]
        self.assertEqual(c["系统回退"], 2)
        self.assertEqual(c["主动不参与"], 0)
        self.assertEqual(c["有效工作窗口"], 0)
        self.assertEqual(c["零餐·晚市回退"], 1)
