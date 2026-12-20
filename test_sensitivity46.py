"""Guards against confounded, incomplete or mis-metered matched observations."""

import json
import tempfile
import unittest
from collections import defaultdict
from contextlib import closing, redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from town import admit21, launch41, meter21, policy, routes16
from town.v45.offline import inline_answer
from town.v46 import low, report, scenarios, study, transport


class PairedStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = admit21.plan21()
        cls.items = scenarios.generate(cls.plan)
        cls.rows = defaultdict(dict)
        for q in cls.items:
            cls.rows[q.actor][q.state, q.order] = q

    def test_only_the_tested_rows_move_between_orders(self):
        for row in self.rows.values():
            for state in scenarios.STATES:
                a, b = (row[state, order] for order in ("0", "1"))
                self.assertEqual(a.form.messages[0], b.form.messages[0])
                x, y = (json.loads(q.form.messages[1]["content"]) for q in (a, b))
                self.assertEqual([i["pick"] for i in x["选项"][:2]], ["0", "1"])
                x["选项"][:2] = reversed(x["选项"][:2])
                self.assertEqual(x, y)
                for pick in ("0", "1", "2", "pass"):
                    for q in (a, b):
                        self.assertEqual(q.evaluate(policy.encode({"pick": pick}))["pick"], pick)
            self.assertEqual(row["work", "base"].form.messages, row["work", "repeat"].form.messages)
            for variant in ("workReverse", "leisureReverse"):
                test = json.loads(row["work", variant].form.messages[1]["content"])
                if variant == "workReverse":
                    test["选项"].reverse()
                else:
                    test["可选顶层字段及合法值"]["leisure"].reverse()
                self.assertEqual(test, json.loads(row["work", "base"].form.messages[1]["content"]))

    def test_cash_does_not_change_eligibility_or_other_facts(self):
        for row in self.rows.values():
            for first, second in (("empty", "tight"), ("stock", "stockTight")):
                high, low = (json.loads(row[state, "0"].form.messages[1]["content"])
                             for state in (first, second))
                self.assertEqual((high["现金"], low["现金"]), (100, 18))
                low["现金"] += 82
                low["本人账本"]["期初"] += 82
                for item in low["选项"]:
                    if "预览" in item:
                        item["预览"]["全额支付后"] += 82
                self.assertEqual(high, low)

    def test_hunger_and_pantry_are_independent(self):
        for row in self.rows.values():
            for state, values in scenarios.STATES.items():
                item = row[state, "0"]
                obs = json.loads(item.form.messages[1]["content"])
                meal = obs["今晚用餐"]
                self.assertEqual((meal["家中可吃餐数"], obs["现金"], meal["今天已吃"],
                                  obs["身体与感受"]["饱腹"]), values)
                self.assertEqual(obs["余餐"], values[0])
                for option in obs["选项"]:
                    if option["pick"] != "pass":
                        self.assertEqual(option["预览"]["如足量到手共可供餐"],
                                         values[0] + 3 * int(option["pick"]))
                self.assertFalse(item.evaluate(None)["valid"])
                self.assertFalse(item.evaluate('{"pick":[1]}')["valid"])
                self.assertFalse(item.evaluate('{"pick":1,"extra":"外卖"}')["valid"])

    def test_study_never_relaxes_formal_guards_or_changes_matched_limits(self):
        for route in self.plan["models"]:
            before = deepcopy(route)
            if route["model"] not in transport.LIMITS:
                with self.assertRaises(ValueError):
                    transport.arm(route, "thinking")
                continue
            direct, treatment = (transport.arm(route, mode) for mode in ("direct", "thinking"))
            a, b = (transport.payload(r, self.items[0].form.messages) for r in (direct, treatment))
            for key in ("enable_thinking", "thinking_budget", "reasoning"):
                a.pop(key, None)
                b.pop(key, None)
            self.assertEqual(a, b)
            self.assertEqual(route, before)
            with self.assertRaises(ValueError):
                routes16.submit(treatment, transport.payload(treatment, self.items[0].form.messages), "")
            with self.assertRaises(ValueError):
                routes16.audit_direct(direct, {"thinking_observed": True})

    def test_every_route_sees_all_items_once_per_mode(self):
        queue = study.jobs(self.plan, self.items)
        arms = defaultdict(set)
        for key, route, item, digest in queue:
            self.assertEqual(policy.fingerprint(transport.payload(route, item.form.messages)), digest)
            arms[route["model"], route["thinking"]].add(item.key)
        self.assertEqual(len(arms), 7)
        self.assertEqual(len(queue), 7 * 15 * scenarios.COUNT)
        self.assertTrue(all(keys == {q.key for q in self.items} for keys in arms.values()))

    def test_inventory_changes_do_not_treat_invalid_or_pass_as_a_purchase(self):
        records = []
        for item in self.items[:15]:
            obs = json.loads(item.form.messages[1]["content"])
            answer = inline_answer(obs)
            if item.state == "stock":
                answer = {"pick": "pass"} if item.order == "0" else {}
            row = item.evaluate(policy.encode(answer))
            records.append(dict(row, observed=False, reasoning=0, cost=0, elapsed=1,
                                output=5, truncated=False))
        result = report.summarize(records)
        contrast = result["同人同序改变处境"]["增加三餐存粮"]
        self.assertEqual(contrast["均有效且有明确选择"], 1)
        self.assertEqual(contrast["减量"], 1)
        self.assertEqual(result["晚市题数不含重复"], 10)
        self.assertEqual(result["晚市有效不含重复"], 9)
        self.assertEqual(result["晚市原样重问"]["选项变化"], 0)

    def test_exploratory_low_mode_is_matched_and_replay_never_resends(self):
        route = next(r for r in self.plan["models"] if r["model"] == transport.GRANITE)
        route = transport.arm(route, "thinking")
        item = self.items[4]
        messages = item.form.messages
        base = transport.payload(route, messages)
        treatment = low.payload(route, messages)
        self.assertEqual(treatment, {**base, "reasoning": {"effort": "low"}})
        key = item.key + "/Granite/thinking"
        jobs = [(key, route, item, policy.fingerprint(treatment))]
        spec = {"cap": 1, "combinedLimit": 800, "previousSpend": {}}
        sent = []

        def simulated(r, body):
            self.assertEqual(treatment, body)
            sent.append(body)
            receipt = launch41.offline_reply(r, {"messages": [{}, {"content": ""}]})
            return dict(receipt, raw='{"pick":1}', thinking_observed=True,
                        reasoning_tokens=2, refusal=False)

        with (
            tempfile.TemporaryDirectory() as temp,
            patch.object(study, "FOLDER", Path(temp)),
            patch.object(study, "OUTPUT", Path(temp) / "out"),
            patch.object(transport, "payload", low.payload),
            transport.meter_payloads(), redirect_stdout(StringIO()),
        ):
            for _ in range(2):
                journal = meter21.Journal(Path(temp) / "study.sqlite", spec)
                with closing(journal.db):
                    meter = transport.Meter(journal, self.plan, 1, simulated, offline=True)
                    self.assertEqual(meter(key, route["model"], messages), '{"pick":1}')
            self.assertEqual(len(sent), 1)
            study.verify(self.plan, spec, jobs)
            with self.assertRaisesRegex(ValueError, "载荷"):
                study.verify(self.plan, spec, [(key, route, item, policy.fingerprint(base))])
