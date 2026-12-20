"""Regression coverage for ordering, retries, recorded wire identity and correction."""

import itertools
import json
import random
import sqlite3
import tempfile
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from test_choice44 import PLAN, fresh
from test_choice45 import market
from town import daily40, engine, launch44, policy
from town.v45 import layout
from town.v48 import session, study
from town.v48.analysis import Positions
from town.v48.balance import allocate, minimum_assignment


class BalancedPositions(unittest.TestCase):
    def test_new_archive_and_trial_are_isolated_from_frozen_runner(self):
        previous = launch44.FOLDER, launch44.TRIAL, launch44.REGISTRATION
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "runs/formal48"
            registration = root / "plan/formal48.json"
            trial = root / "runs/probe44_position48"
            for path in (folder, registration.parent, trial):
                path.mkdir(parents=True)
            proof = {"calls": 1}
            spec = {"stage": folder.name, "validation48": policy.fingerprint(proof), "source": {}}
            registration.write_text(policy.encode(spec), "utf8")
            (folder / "manifest.json").write_text(policy.encode(spec), "utf8")
            (trial / "verified.json").write_text(policy.encode(proof), "utf8")
            with (
                patch.multiple(
                    study, ROOT=root, FOLDER=folder, REGISTRATION=registration, TRIAL=trial
                ),
                study.runtime(),
            ):
                launch44.archive_sources(folder, spec)
                launch44.archive_sources(folder, spec)
                with zipfile.ZipFile(folder / "town-source.zip") as archive:
                    self.assertIn("plan/formal48.json", archive.namelist())
                    self.assertNotIn("plan/formal44.json", archive.namelist())
        self.assertEqual(previous, (launch44.FOLDER, launch44.TRIAL, launch44.REGISTRATION))

    def test_optimal_cost_agrees_with_all_permutations(self):
        rng = random.Random(4801)
        for size in range(1, 7):
            for _ in range(5):
                costs = [[rng.randrange(10) for _ in range(size)] for _ in range(size)]

                def cost(rows, matrix=costs):
                    return sum(matrix[row][rank] for rank, row in enumerate(rows))

                chosen = minimum_assignment(costs)
                self.assertEqual(sorted(chosen), list(range(size)))
                self.assertEqual(cost(chosen), min(map(cost, itertools.permutations(range(size)))))

    def test_exact_cycles_are_isolated_by_model_type_and_width(self):
        counts = {}
        for index in range(80):
            for model in ("a", "b"):
                key = f"1/{index}/0/work"
                order = allocate(counts, key, model, "leisure", daily40.OPTIONS)
                self.assertCountEqual(order, daily40.OPTIONS)
                for row in counts[model]["leisure"]["8"].values():
                    self.assertLessEqual(max(row) - min(row), 1)
                allocate(counts, key, model, "work", ["pass", "job1", "job2"][: 2 + index % 2])
        for model in counts.values():
            self.assertEqual(model["leisure"]["8"]["不指定"], [10] * 8)
            self.assertEqual(model["work"]["2"]["pass"], [20, 20])
            self.assertEqual(sum(model["work"]["3"]["pass"]), 40)

    def test_only_original_options_may_be_shown(self):
        obs = {"选项": [{"pick": "123"}, {"pick": "456"}], "可选顶层字段及合法值": {}}
        mapping = {"123": "pass", "456": "job9"}
        for order in (["job9"], ["pass", "pass"], ["job9", "job8"]):
            with self.assertRaises(ValueError):
                session.arrange(deepcopy(obs), mapping, {}, {"work": order})

    def test_evening_leisure_does_not_reorder_food_or_change_its_code(self):
        view = market()
        view.messages[0]["content"] = (
            "请同时填写pick和leisure。leisure从列表中选择一项，"
            '放弃主行动也可选，不想指定就填“不指定”。"leisure":"活动名"'
        )
        obs = json.loads(view.messages[1]["content"])
        obs["可选顶层字段及合法值"]["leisure"] = list(daily40.OPTIONS)
        view.messages[1]["content"] = policy.encode(obs)
        key = "210801/1/0/market"
        form = layout.question(key, view.messages)
        original = json.loads(form.messages[1]["content"])
        order = list(reversed(daily40.OPTIONS))

        def send(_, model, messages):
            shown = json.loads(messages[1]["content"])
            self.assertEqual(shown["选项"], original["选项"])
            rows = shown["可选顶层字段及合法值"]["leisure"]
            self.assertEqual([r["活动"] for r in rows], order)
            return policy.encode({"pick": "pass", "leisure": rows[0]["编号"]})

        with session.protocol():
            agent = session.BalancedSession(fresh(), PLAN, None, send)
            agent.orders[key] = {"leisure": order}
            agent.context.key = key
            agent.context.validation = view, view.mapping.values(), obs["可选顶层字段及合法值"]
            raw = agent.request(agent.routes[0], deepcopy(view.messages), view.budget)
            self.assertEqual(json.loads(view.decode(raw)), {"pick": "pass", "leisure": "不指定"})

    def test_worker_count_retries_and_playback_preserve_wire(self):
        def run(workers):
            seen = {}

            def send(key, route, messages):
                if "/social/" in key:
                    return '{"action":"本次不参与"}'
                obs = json.loads(messages[1]["content"])
                seen[key] = obs
                if key.endswith("/0/work/1"):
                    return "{}"
                fields = obs["可选顶层字段及合法值"]
                answer = {
                    "pick": next(
                        r["pick"] for r in obs["选项"] if r["行动"].startswith("本次不参与")
                    )
                }
                if "leisure" in fields:
                    option = fields["leisure"][0]
                    answer["leisure"] = option.get("leisure", option.get("编号"))
                return policy.encode(answer)

            with session.protocol(), ThreadPoolExecutor(workers) as pool:
                world = fresh(10)
                agent = session.BalancedSession(world, PLAN, pool, send)
                engine.advance(world, decisions=agent)
                key = "210801/1/0/work"
                self.assertEqual(seen[key + "/1"], seen[key + "/2"])
                self.assertEqual(agent.playback_context(key)["模型所见"], seen[key + "/1"])
                for row in agent.log.values():
                    if row["key"].endswith("/work"):
                        self.assertEqual(row["result"][0], "pass")
                        menus = row["menu41"]["position48"]
                        self.assertEqual(
                            json.loads(row["attempts"][0]["raw"])["leisure"], menus["leisure"][0][0]
                        )
                return world["exposures48"], seen

        counts, observed = run(1)
        self.assertEqual((counts, observed), run(5))
        self.assertEqual(sum(sum(m["leisure"]["8"]["不指定"]) for m in counts.values()), 10)

    def test_restart_cannot_overwrite_a_committed_display(self):
        from threading import RLock

        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE positions48(k PRIMARY KEY,model,messagesHash,presentation)")
            meter = SimpleNamespace(lock=RLock(), db=db)
            order = {"work": [["job1", "222"], ["pass", "777"]]}
            session.persist(meter, "k", "model", "hash", order)
            session.persist(meter, "k", "model", "hash", order)
            with self.assertRaises(ValueError):
                session.persist(meter, "k", "model", "hash", {"work": order["work"][::-1]})
            self.assertEqual(db.execute("SELECT count(*) FROM positions48").fetchone()[0], 1)


class PositionCorrection(unittest.TestCase):
    def test_first_only_bias_is_corrected_with_observed_mix_of_widths(self):
        positions = Positions()
        for order in [["A", "B"]] * 9 + [["B", "A"]]:
            positions.add("m", "work", order, order[0])
        for order in (["A", "B", "C"], ["B", "A", "C"], ["B", "C", "A"]):
            positions.add("m", "work", order, order[0])
        row = next(r for r in positions.summary() if r["选项ID"] == "A")
        self.assertAlmostEqual(row["原始选择率"], 10 / 13)
        self.assertAlmostEqual(row["全样本位置校正率"], (10 / 2 + 3 / 3) / 13)

    def test_missing_positions_do_not_become_zero_or_imputed_passes(self):
        positions = Positions()
        positions.add("m", "leisure", ["不指定", "游戏"], "不指定")
        positions.add("m", "leisure", ["游戏", "不指定"], None)
        positions.add("m", "leisure", ["不指定"], "不指定")
        row = next(r for r in positions.summary() if r["选项ID"] == "不指定")
        self.assertEqual((row["展示"], row["有效"], row["选中"]), (3, 2, 2))
        self.assertEqual(row["覆盖率"], 0.5)
        self.assertIsNone(row["全样本位置校正率"])
        self.assertEqual(row["可比位置校正率"], 1)
