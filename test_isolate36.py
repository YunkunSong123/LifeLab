"""A malformed authorization must not block another resident's valid transaction."""

import json
import tempfile
import unittest
from collections import Counter
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from town import (
    admit21,
    audit30,
    decision31,
    launch21,
    launch28,
    launch30,
    meter21,
    policy,
    server,
    session33,
    social30,
)


class IsolatedAuthorization(unittest.TestCase):
    def test_exhausted_intent_and_consent_only_block_their_own_gifts(self):
        letters = {3: "明天我会给你5币。", 1: "明晚我会送给你5币。"}

        def fake(route, body):
            result = launch21.simulated(route, body)
            system, user = (m["content"] for m in body["messages"])
            if user.startswith("我的原信 "):
                answer = {"intent": "发起人" if letters[3] in user else "赠款"}
            elif user.startswith("今天第") and "decision" in user:
                answer = {"decision": "是" if letters[1] in user else "确认"}
            elif social30.INSTRUCTION in system:
                if "\n可选行动\n" in user:
                    answer = {"action": "承诺赠5币"}
                else:
                    name = json.loads(user.split("本人 ", 1)[1].splitlines()[0])
                    actor = int(name.rsplit("#", 1)[1])
                    peer = user.split("可选姓名和编号\n")[1].split(" / ")[0]
                    answer = {
                        "to": peer,
                        "message": letters.get(actor, "我明天会赠5币。"),
                    }
            elif user.startswith("{") and "本人账本" in user:
                answer = {
                    "pick": next(
                        item["编号"]
                        for item in json.loads(user)["选项"]
                        if item["行动"].startswith("本次不参与")
                    )
                }
            else:
                return result
            result["raw"] = policy.encode(answer)
            return result

        plan = admit21.plan21()
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(launch21.STAGES, formal=([210801], 1)),
        ):
            journal = meter21.Journal(
                Path(tmp) / "study.sqlite", {"stage": "offline36"}
            )
            with closing(journal.db):
                meter = launch28.ReliableMeter(journal, plan, 100, fake, offline=True)
                launch28.simulate(
                    journal,
                    plan,
                    meter,
                    session_type=session33.ContinuingSession,
                    settings=launch30.SETTINGS,
                    stage="offline36",
                )
                self.assertFalse(audit30.inspect(journal.db)[1])
                world = journal.latest(1)
                log = server.unpack(
                    journal.db.execute(
                        "SELECT log FROM decisions WHERE id=1 AND day=1"
                    ).fetchone()[0]
                )

        self.assertEqual(world["day"], 1)
        session33.verify_day(world, log)
        approved = {p["actor"] for p in world["pledges30"]}
        self.assertTrue(approved)
        self.assertTrue(approved.isdisjoint(letters))
        self.assertFalse(
            any(
                event["kind"] in ("message", "returned") and event["actor"] in letters
                for event in world["evidence"]
            )
        )
        for actor in letters:
            with self.subTest(actor=actor):
                row = log[f"210801/1/{actor}/social"]
                review = row["confirmation33"]
                self.assertEqual(row["receipt"]["结果"], "技术原因未执行")
                self.assertEqual(
                    row["receipt"]["技术未执行"], ["intent" if actor == 3 else "social"]
                )
                self.assertEqual(
                    row["receipt"]["交易复核"][0]["决定"], "技术原因未执行"
                )
                self.assertEqual(
                    len(review["scope34"]["attempts"]), 12 if actor == 3 else 1
                )
                self.assertEqual(
                    len(review["checks"][0]["attempts"]), 0 if actor == 3 else 8
                )
                counts = Counter()
                launch21.count_decision(counts, row)
                self.assertEqual(counts["技术未执行"], 1)
                for key in (
                    "主动放弃",
                    "明确撤回事项",
                    "交易方向拦截",
                    "选对象时撤回",
                    "回退",
                ):
                    self.assertEqual(counts[key], 0, key)
                decision31.replay(row)
                session33.replay_order(row, "social")
                bad = deepcopy(row)
                record = bad["confirmation33"]
                if actor == 3:
                    record["scope34"]["attempts"][-1]["raw"] = '{"intent":"赠款"}'
                else:
                    record["checks"][0]["attempts"][-1]["raw"] = '{"decision":"确认"}'
                with self.assertRaises(ValueError):
                    decision31.replay(bad)
