"""Check the boundary between metered model calls and day settlement."""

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
    confirm33,
    decision31,
    engine,
    identity32,
    launch21,
    launch28,
    launch30,
    meter21,
    policy,
    probe31,
    server,
    session33,
    social30,
)


class AuthorizationSession(unittest.TestCase):
    def test_named_gift_cannot_bind_another_person(self):
        with self.assertRaisesRegex(ValueError, "受赠人"):
            identity32.pledge_text("姜知夏#40", "明日晚市后，我把5币赠给方知夏#53。")
        identity32.pledge_text("方知夏#53", "明日晚市后，我把5币赠给方知夏#53。")
        identity32.pledge_text("姜知夏#40", "听方知夏#53说你最近缺钱，我把5币送给你。")

    def test_no_retry_after_a_clear_denial_and_no_approval_by_synonym(self):
        for no in ("否", "否,撤回", "否，取消行动及附信"):
            self.assertEqual(
                confirm33.decide(policy.encode({"decision": no}), accept_denials=True),
                "撤回",
            )
        for ambiguous in ("是", "赞成", "否，确认", "取消还是同意"):
            with self.assertRaises(ValueError):
                confirm33.decide(
                    policy.encode({"decision": ambiguous}), accept_denials=True
                )

    def test_bad_confirmation_never_reopens_or_executes_draft(self):
        case = social_case()
        view = probe31.prepare_view(case, "plain", "normal")
        sent = []

        def send(key, model, messages):
            sent.append(key)
            if "/action/" in key:
                return policy.encode({"action": "承诺赠5币"})
            if "/target/" in key:
                return policy.encode({"to": case["recipient"]})
            return '{"decision":"确认","decision":"撤回"}'

        w = engine.create(100, 210801, launch30.SETTINGS)
        session = session33.Session(w, admit21.plan21(), None, send)
        session.context.key = "210801/1/0/social"
        session.context.validation = (view, view.mapping.values(), None)
        with self.assertRaisesRegex(ValueError, "交易确认连续无效"):
            session.request("test", view.messages, None)
        self.assertEqual(len(sent), 2 + launch28.MAX_ANSWERS)
        self.assertFalse(session.log)

    def test_real_batch_withdrawal_feedback_restart_and_tampering(self):
        def fake(route, body):
            result = launch21.simulated(route, body)
            system, user = (m["content"] for m in body["messages"])
            if user.startswith("我的原信 "):
                self.assertEqual(body["max_tokens"], 256)
                self.assertNotIn("承诺赠5币", user)
                result["raw"] = policy.encode({"intent": "赠款"})
            elif (
                user.startswith(("本人资料 ", "本人情况 ", "今天第"))
                and "decision" in user
            ):
                # One model accepts, all others withdraw.
                decision = (
                    "确认" if route["model"] == plan["models"][0]["model"] else "否"
                )
                self.assertEqual(body["max_tokens"], 256)
                result["raw"] = policy.encode({"decision": decision})
            elif social30.INSTRUCTION in system:
                self.assertNotIn("max_tokens", body)
                if "\n可选行动\n" in user:
                    answer = {"action": "承诺赠5币"}
                else:
                    peer = user.split("可选姓名和编号\n")[1].split(" / ")[0]
                    answer = {"to": peer, "message": "我明天会赠5币。"}
                result["raw"] = policy.encode(answer)
            elif user.startswith("{") and "本人账本" in user:
                obs = json.loads(user)
                fields = obs["可选顶层字段及合法值"]
                answer = {
                    "pick": next(
                        opt["编号"]
                        for opt in obs["选项"]
                        if not opt["行动"].startswith("本次不参与")
                    )
                }
                if "aid" in fields:
                    answer["aid"] = "亲友赠餐"
                if "pool" in fields:
                    answer["pool"] = "合作"
                result["raw"] = policy.encode(answer)
            return result

        plan = admit21.plan21()
        spec, limit = social_spec(plan)
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(launch21.STAGES, formal=([210801], 2)),
        ):
            for restart in (False, True):
                journal = meter21.Journal(Path(tmp) / "study.sqlite", spec)
                with closing(journal.db):
                    meter = launch28.ReliableMeter(
                        journal, plan, limit, self.fail if restart else fake, True
                    )
                    launch28.simulate(
                        journal,
                        plan,
                        meter,
                        session_type=session33.Session,
                        settings=launch30.SETTINGS,
                        stage="offline33",
                    )
                    self.assertFalse(audit30.inspect(journal.db)[1])
                    world = journal.latest(1)
                    log = server.unpack(
                        journal.db.execute(
                            "SELECT log FROM decisions WHERE id=1 AND day=2"
                        ).fetchone()[0]
                    )
                    session33.verify_day(world, log)
                    day2 = session33.Session(world, plan, None, self.fail)
                    day2.log = log
                    cancelled = []
                    approved = []
                    checked = set()
                    for key, row in log.items():
                        if "confirmation33" not in row:
                            continue
                        checks = row["confirmation33"]["checks"]
                        self.assertEqual(len(checks), len(row["receipt"]["交易复核"]))
                        _, actor, slot = key.rsplit("/", 2)
                        checked.add(slot)
                        context = day2.playback_context(key)
                        if slot != "social":
                            self.assertEqual(len(context["复核时所见"]), len(checks))
                            continue
                        self.assertEqual(len(context["模型所见"]), 4)
                        if checks[0]["decision"] == "撤回":
                            self.assertEqual(row["receipt"]["结果"], "已撤回")
                            self.assertEqual(row["result"], ["pass", ""])
                            cancelled.append(int(actor))
                        else:
                            approved.append(int(actor))
                    self.assertTrue(cancelled and approved)
                    self.assertEqual(checked, {"social", "work", "market"})
                    self.assertEqual(
                        {p["actor"] for p in world["pledges30"]}, set(approved)
                    )
                    self.assertFalse(
                        any(
                            e["kind"] in ("message", "returned")
                            and e["actor"] in cancelled
                            for e in world["evidence"]
                        )
                    )
                    row = log[f"210801/2/{cancelled[0]}/social"]
                    bad = deepcopy(row)
                    bad["confirmation33"]["checks"][0]["attempts"][0]["raw"] = (
                        '{"decision":"确认"}'
                    )
                    with self.assertRaises(ValueError):
                        decision31.replay(bad)
                    bad = deepcopy(row)
                    del bad["confirmation33"]
                    with self.assertRaises(ValueError):
                        session33.replay_order(bad, "social")
                    world["ledger"].append([cancelled[0], approved[0], 5, "朋友互助"])
                    with self.assertRaisesRegex(ValueError, "未经确认"):
                        session33.verify_day(world, log)
