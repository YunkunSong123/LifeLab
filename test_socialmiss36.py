"""Social format misses must be reproducible, inert and distinct from opting out."""

import json
import unittest
from copy import deepcopy

from town import (
    admit21,
    cognition17,
    decision31,
    engine,
    launch30,
    mail35,
    policy,
    session33,
)


class SocialMiss(unittest.TestCase):
    def setUp(self):
        self.key = "210801/1/0/social"
        self.person = {"id": 0, "name": "林青"}
        self.obs = {
            "日": 1,
            "分钟": 600,
            "本人": "林青#0",
            "来信": [],
            "本人最近发出": [],
            "未读信件或续页数": 0,
            "提示": "",
            "选项": [
                {"编号": "321", "行动": "写信"},
                {"编号": "742", "行动": "本次不参与"},
            ],
            "可选顶层字段及合法值": {"to": ["林海#1"], "reflection": "私人短记"},
        }
        self.view = cognition17.Presentation(
            [
                {"role": "system", "content": ""},
                {"role": "user", "content": policy.encode(self.obs)},
            ],
            {"321": "mail", "742": "pass"},
            None,
            policy.UNLIMITED,
        )
        self.world = engine.create(100, 210801, launch30.SETTINGS)
        self.plan = admit21.plan21()

    def request(self, replies, session_type=session33.ContinuingSession):
        queued = iter(replies)
        session = session_type(self.world, self.plan, None, lambda *_: next(queued))
        session.context.key = self.key
        session.context.validation = self.view, self.view.mapping.values(), None
        raw = session.request("test", self.view.messages, None)
        self.assertEqual(list(queued), [])
        return {
            **session.context.validation_result,
            "messages": self.view.messages,
            "mapping": self.view.mapping,
            "budget": None,
            "attempts": [{"raw": raw}],
            "result": [json.loads(self.view.decode(raw))["pick"], ""],
            "status": "valid",
        }

    def test_failed_stage_only_drops_draft_and_keeps_inbox_visible(self):
        action = '{"action":"写信","reflection":"不能记住这份草稿"}'
        for phase, replies in (
            ("action", ["{}"] * 8),
            ("target", [action] + ['{"to":"未登记#999","message":"测试"}'] * 8),
        ):
            with self.subTest(phase=phase):
                row = self.request(replies)
                self.assertEqual(row["socialMiss36"], phase)
                self.assertEqual([s["raw"] for s in row["phases31"]], replies)
                self.assertNotIn("confirmation33", row)
                self.assertEqual(row["attempts"], [{"raw": '{"pick":"742"}'}])
                answer, prompts = decision31.replay(row)
                self.assertEqual(answer, {"pick": "pass"})
                self.assertEqual(len(prompts), len(replies))
                self.assertEqual(session33.replay_order(row, "social")[0], answer)
                start = {"seed": 210801, "day": 0, "people": [self.person]}
                choice = {
                    "kind": "choice",
                    "slot": "social",
                    "actor": 0,
                    "time": 600,
                    "pick": "pass",
                    "extras": {},
                }
                world = dict(start, day=1, evidence=[choice])
                result = mail35.trace(start, [(world, {self.key: row})])
                self.assertEqual(result["errors"], [])
                self.assertEqual(result["letters"], [])

    def test_no_implicit_opt_in_or_missing_receipt(self):
        for prefix in ([], ['{"action":"写信"}']):
            with self.assertRaisesRegex(ValueError, "连续无效"):
                self.request(prefix + ["{}"] * 8, decision31.Session)
            with self.assertRaisesRegex(ValueError, "文本回执"):
                self.request(prefix + ["{}"] * 7 + [None])

    def test_replay_rejects_forged_misses_and_altered_settlement(self):
        row = self.request(["{}"] * 8)
        for change in (
            {"socialMiss36": "target"},
            {"answerNumber": 7},
            {"confirmation33": {}},
            {"attempts": [{"raw": '{"pick":"742","reflection":"私记"}'}]},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                decision31.replay({**row, **change})
        missing = deepcopy(row)
        missing["phases31"][0]["raw"] = None
        with self.assertRaises(ValueError):
            decision31.replay(missing)
        explicit = self.request(["{}"] * 7 + ['{"action":"本次不参与"}'])
        self.assertNotIn("socialMiss36", explicit)
        with self.assertRaises(ValueError):
            decision31.replay(dict(explicit, socialMiss36="action"))
