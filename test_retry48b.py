"""Ensure the work-code recovery never changes the original question or selects for a model."""

import json
import unittest
from copy import deepcopy
from types import SimpleNamespace

from test_choice44 import PLAN, fresh
from town import engine, policy
from town.v48 import session
from town.v48b import retry


class WorkRetry(unittest.TestCase):
    def test_wrong_field_codes_remain_invalid_and_only_the_prompt_changes(self):
        world = fresh(5)
        observed = []

        class NextWindow(Exception):
            pass

        def send(key, model, messages):
            if len(observed) == 8:
                raise NextWindow
            self.assertIn("/work/", key)
            obs = json.loads(messages[1]["content"])
            fields = obs["可选顶层字段及合法值"]
            observed.append(deepcopy(obs))
            if len(observed) < 8:
                # In 0.48 these valid *secondary* codes were being copied into pick.
                field = "hours" if len(observed) == 1 else "goal"
                choice = fields[field][0]
                return policy.encode(
                    {
                        "pick": choice.get("编号", choice.get(field)),
                        "leisure": fields["leisure"][0]["leisure"],
                    }
                )
            return policy.encode(
                {
                    "pick": next(
                        r["pick"] for r in obs["选项"] if r["行动"].startswith("本次不参与")
                    ),
                    "leisure": fields["leisure"][-1]["leisure"],
                }
            )

        with retry.protocol(), session.protocol():
            agent = session.BalancedSession(world, PLAN, SimpleNamespace(map=map), send)
            with self.assertRaises(NextWindow):
                engine.advance(world, decisions=agent)
        first = observed[0]
        row = next(iter(agent.log.values()))
        self.assertEqual(row["answerNumber"], 8)
        self.assertEqual(row["result"][0], "pass")
        self.assertIsInstance(first["请作答"], str)
        self.assertEqual(
            retry.original_question(row["key"], row["messages"]).messages,
            retry.question(row["key"], row["messages"]).messages,
        )
        for index, obs in enumerate(observed[1:8], 2):
            end = obs["请作答"]
            self.assertEqual(end["本次作答序号"], index)
            self.assertEqual(obs["选项"], first["选项"])
            self.assertEqual(end["pick三位编号单选"], [item["pick"] for item in first["选项"]])
            self.assertEqual(
                end["leisure两位编号单选"],
                [item["leisure"] for item in first["可选顶层字段及合法值"]["leisure"]],
            )
            if index >= 4:
                self.assertEqual(
                    [item["pick"] for item in end["主行动核对"]], end["pick三位编号单选"]
                )
