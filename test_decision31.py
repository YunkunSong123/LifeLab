"""Regression tests for metering, replay, and settlement of split decisions."""

import json
import tempfile
import unittest
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from offline_fixtures import social_spec
from social_fixture import social_case
from town import (
    admit21,
    audit30,
    choice31,
    decision31,
    engine,
    launch21,
    launch28,
    launch30,
    meter21,
    plain31,
    policy,
    server,
    social30,
)


class SplitDecisions(unittest.TestCase):
    def test_five_coins_and_one_meal_cannot_be_interchanged(self):
        for text in ("送你10币", "不赠5币", "明天给你一餐", "不会给你5币"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                plain31.check_pledge("pledgeCash", text)
        plain31.check_pledge("pledgeMeal", "我不赠5币，只送一餐。")
        plain31.check_pledge("pledgeCash", "我赠五币，不送一餐。")

    def test_invalid_targets_cannot_fall_back_or_reopen_action(self):
        from town import probe31

        case = social_case()
        view = probe31.prepare_view(case, "plain", "normal")
        w = engine.create(100, 210801, launch30.SETTINGS)
        sent = []

        def send(key, model, messages):
            sent.append(key)
            if "/action/" in key:
                return policy.encode({"action": "写信"})
            return policy.encode({"to": "未登记#999", "message": "今天晴。"})

        session = decision31.Session(w, admit21.plan21(), None, send)
        session.context.key = "210801/1/0/social"
        session.context.validation = (view, view.mapping.values(), None)
        with self.assertRaisesRegex(ValueError, "连续无效"):
            session.request("test", view.messages, None)
        self.assertEqual(len(sent), 1 + launch28.MAX_ANSWERS)
        self.assertEqual(sum("/action/" in k for k in sent), 1)
        self.assertFalse(session.log)

    def test_numbered_projects_and_cancel(self):
        from town import probe31

        case = social_case()
        view = probe31.prepare_view(case, "plain", "normal")
        code = next(k for k, v in view.mapping.items() if v == case["target"])
        for target, pick in (
            ({"to": code}, case["target"]),
            ({"cancel": True}, "pass"),
        ):
            answers = iter([{"action": "接受合作邀请"}, target])
            raw, _ = choice31.decide(
                view,
                lambda *_, answers=answers: policy.encode(next(answers)),
                plain=True,
            )
            self.assertEqual(json.loads(view.decode(raw))["pick"], pick)

    def test_production_guard_never_fills_a_message_or_guesses_a_recipient(self):
        from town import probe31

        case = social_case()
        view = probe31.prepare_view(case, "plain", "normal")
        replies = iter(
            [
                {"action": "写信"},
                {"to": 4, "message": "明天交流园艺。"},
                {"to": case["recipient"], "message": "写给收件人的信"},
                {"to": case["recipient"], "message": "明天交流园艺。"},
            ]
        )
        raw, trace = choice31.decide(
            view,
            lambda *_: policy.encode(next(replies)),
            attempts=3,
            plain=True,
            checked=True,
        )
        self.assertEqual(len(trace), 4)
        self.assertEqual(
            [x["phase"] for x in trace], ["action", "target", "target", "target"]
        )
        self.assertIn("占位", trace[2]["error"])
        self.assertEqual(json.loads(raw)["message"], "明天交流园艺。")
        case = social_case()
        view = probe31.prepare_view(case, "plain", "normal")
        code = next(k for k, v in view.mapping.items() if v == case["target"])
        replies = iter([{"action": "接受合作邀请"}, {"to": int(code)}])
        raw, _ = choice31.decide(
            view, lambda *_: policy.encode(next(replies)), plain=True, checked=True
        )
        self.assertEqual(json.loads(raw), {"pick": code})

    def test_offline_two_days_two_towns_replay_and_delivery_integrity(self):
        def fake(route, body):
            result = launch21.simulated(route, body)
            if social30.INSTRUCTION in body["messages"][0]["content"]:
                self.assertNotIn("max_tokens", body)
                obs = body["messages"][1]["content"]
                self.assertNotIn("本人本次意愿", obs)
                if "\n可选行动\n" in obs:
                    answer = {"action": "承诺赠5币"}
                else:
                    peer = obs.split("可选姓名和编号\n")[1].split(" / ")[0]
                    answer = {"to": peer, "message": "我明天会赠5币。"}
                result.update(raw=policy.encode(answer))
            return result

        plan = admit21.plan21()
        spec, limit = social_spec(plan)
        self.assertAlmostEqual(limit + sum(spec["previousSpend"].values()), 800)
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(launch21.STAGES, formal=([210801, 210802], 2)),
        ):
            path = Path(folder) / "study.sqlite"
            for retry in (False, True):
                journal = meter21.Journal(path, spec)
                with closing(journal.db):
                    submit = self.fail if retry else fake
                    meter = launch28.ReliableMeter(journal, plan, limit, submit, True)
                    launch28.simulate(
                        journal,
                        plan,
                        meter,
                        session_type=decision31.Session,
                        settings=launch30.SETTINGS,
                        stage="offline31",
                    )
                    self.assertFalse(audit30.inspect(journal.db)[1])
                    for arm in (1, 2):
                        w = journal.latest(arm)
                        self.assertEqual(w["day"], 2)
                        log = server.unpack(
                            journal.db.execute(
                                "SELECT log FROM decisions WHERE id=? AND day=2", (arm,)
                            ).fetchone()[0]
                        )
                        decision31.verify_day(w, log)
                        self.assertTrue(w["pledges30"])
                        row = next(v for k, v in log.items() if k.endswith("/social"))
                        self.assertEqual(
                            [t["phase"] for t in row["phases31"]], ["action", "target"]
                        )
                        damaged = deepcopy(row)
                        damaged["phases31"][0]["prompt"] = "changed"
                        with self.assertRaisesRegex(ValueError, "分步回答"):
                            decision31.replay(damaged)
                        w["pledges30"][0]["action"] = "pledgeMeal"
                        with self.assertRaisesRegex(ValueError, "承诺登记"):
                            decision31.verify_day(w, log)
                        w["pledges30"][0]["action"] = "pledgeCash"
                        message = next(
                            e for e in w["evidence"] if e["kind"] == "message"
                        )
                        message["peer"] = message["actor"]
                        with self.assertRaisesRegex(ValueError, "投递数量或对象"):
                            decision31.verify_day(w, log)
