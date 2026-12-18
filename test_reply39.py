"""Invitation replies must not authorize or suppress the active decision."""

import json
import unittest
from collections import Counter

from town import (
    choice31,
    cognition17,
    decision31,
    launch21,
    launch28,
    meter21,
    policy,
    reply39,
)


def social_window(count=1, *, invites=True):
    rows = [
        {
            "编号": i,
            "发起人": f"居民{i}#{i}",
            "类型": ("见面", "交友", "约会")[i % 3],
            "提出日": 1,
            "截止日": 3,
        }
        for i in range(count)
    ]
    options = {
        "pass": "本次不参与",
        "mail": "日常互动",
        "meet0": "见面 · 乙，见面1次（#25）",
        "friend0": "提议交友 · 乙，见面1次（#25）",
    }
    mapping = {str(100 + i): key for i, key in enumerate(options)}
    obs = {
        "本人": "甲#26",
        "日": 2,
        "提示": "",
        "简化社交": True,
        "来信": [],
        "本人最近发出": [],
        "可选顶层字段及合法值": {"to": ["乙#25"], "outing": ["散步"]},
        "选项": [{"编号": code, "行动": options[key]} for code, key in mapping.items()],
    }
    if invites:
        obs.update(邀约规则="邀约可跨组回应", 待回应邀约=rows)
    messages = [
        {"role": "system", "content": ""},
        {"role": "user", "content": policy.encode(obs)},
    ]
    return cognition17.Presentation(messages, mapping, None, policy.UNLIMITED)


def decide(view, *answers):
    stream = iter(answers)

    def send(phase, attempt, prompt):
        reply = next(stream)
        return reply if isinstance(reply, str) else policy.encode(reply)

    raw, trace = choice31.decide(view, send, attempts=launch28.MAX_ANSWERS)
    answer = json.loads(view.decode(raw))
    row = {
        "key": "210801/2/26/social",
        "messages": view.messages,
        "mapping": view.mapping,
        "status": "valid",
        "result": [answer["pick"], answer.get("message", "")],
        "phases31": trace,
        "attempts": [{"raw": raw}],
    }
    _, prompts = decision31.replay(row)
    return row, [prompt[1]["content"] for prompt in prompts]


class IndependentReplies(unittest.TestCase):
    def test_no_pending_invites_or_legacy_world_needs_no_reply(self):
        for view in (social_window(0), social_window(invites=False)):
            row, prompts = decide(view, {"action": "本次不参与"})
            self.assertEqual(len(prompts), 1)
            self.assertEqual(reply39.decisions(row), {})
            self.assertFalse(reply39.missed(row))
        self.assertNotIn("跨组", prompts[0])

    def test_replies_and_active_mail_are_separately_authorized(self):
        row, prompts = decide(
            social_window(3),
            {"0": "接受", "1": "拒绝"},
            {"action": "日常互动"},
            {"to": 25, "act": "鼓励"},
        )
        self.assertEqual(row["result"], ["mail", "鼓励"])
        self.assertEqual(reply39.decisions(row), {0: "接受", 1: "婉拒", 2: "暂缓"})
        self.assertEqual(
            [s["phase"] for s in row["phases31"]], ["reply", "action", "target"]
        )
        self.assertNotIn("可选行动", prompts[0])
        self.assertIn("本次邀约回应", prompts[1])
        self.assertNotIn("待回应邀约", prompts[1])
        row["phases31"][0]["raw"] = '{"0":"婉拒"}'
        with self.assertRaises(ValueError):
            decision31.replay(row)

    def test_invalid_reply_cannot_implicitly_authorize_another_person(self):
        row, prompts = decide(
            social_window(2),
            '{"0":"接受","0":"婉拒"}',
            {"1": "接受", "2": "婉拒"},
            {"00": "接受"},
            {"0": True},
            {},
            {"action": "见面"},
            {"to": 25},
        )
        self.assertEqual(reply39.decisions(row), {0: "暂缓", 1: "暂缓"})
        self.assertFalse(reply39.missed(row))
        self.assertEqual(row["result"][0], "meet0")
        self.assertIn("跨组", prompts[-1])
        self.assertNotIn("互选后见面", prompts[-1])

    def test_failed_page_does_not_suppress_the_next_page_or_primary_action(self):
        row, prompts = decide(
            social_window(13),
            *[{"12": "接受"}] * launch28.MAX_ANSWERS,
            {"12": "婉拒"},
            {"action": "提议交友"},
            {"to": 25},
        )
        self.assertTrue(reply39.missed(row))
        self.assertEqual(reply39.decisions(row), {12: "婉拒"})
        self.assertNotIn("居民12#12", prompts[0])
        self.assertIn("居民12#12", prompts[-3])
        self.assertEqual(row["result"][0], "friend0")
        self.assertNotIn("outing", prompts[-1])
        self.assertEqual(row["phases31"][-3]["phase"], "reply2")
        self.assertEqual(row["phases31"][-3]["attempt"], 1)
        counts = Counter()
        launch21.count_decision(counts, row)
        self.assertEqual(counts["重试"], launch28.MAX_ANSWERS - 1)

    def test_reply_route_keeps_the_structured_answer_limit(self):
        view = social_window()
        obs = json.loads(view.messages[1]["content"])
        messages = reply39.prompt(obs, obs["待回应邀约"], 1)
        journal = meter21.Journal(":memory:", {})
        self.addCleanup(journal.db.close)
        plan = {
            "models": [{"model": "local", "max_tokens": 256}],
            "exchange_assumption": 1,
        }
        meter = launch28.ReliableMeter(journal, plan, 1, None, offline=True)
        route = meter.route_for("210801/2/26/social/reply/1", "local", messages)
        self.assertEqual(route["max_tokens"], 256)
