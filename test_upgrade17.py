"""Cross-layer regression checks for cognition, consent, replay and measurement isolation."""

import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from town import bank16, bank17, engine, measure17, routes16, screen16, trial17
from town.cognition17 import (
    AgentSession,
    DecisionTransport,
    Presentation,
    aliases,
    financial_preview,
    personal_memory,
    remember,
)
from town.demo17 import check, first_visible
from town.policy import encode, fingerprint, validate


class Upgrades(unittest.TestCase):
    def test_direct_payloads_and_old_request_rejection(self):
        plan, _ = trial17.check_direct()
        bodies = [routes16.payload(r, []) for r in plan["models"]]
        for body in bodies:
            self.assertEqual(body["max_tokens"], 256)
            self.assertNotIn("thinking_budget", body)
        for body in bodies[:2]:
            self.assertIs(body["enable_thinking"], False)
        self.assertEqual(bodies[2]["reasoning"], {"effort": "none"})
        for body in bodies[3:]:
            self.assertNotIn("reasoning", body)
        old = screen16.configuration()["models"][2]
        with patch("urllib.request.build_opener") as opener:
            with self.assertRaisesRegex(ValueError, "直接回答请求"):
                routes16.submit(old, routes16.payload(old, []), "")
            opener.assert_not_called()

    def test_r1_missing_receipt_stops_before_other_requests_and_resume(self):
        plan, digest = trial17.check_direct()
        calls = []

        def send(route, body):
            calls.append(route["model"])
            return {
                "model": route["model"],
                "provider": "SiliconFlow",
                "input": 50,
                "output": 2,
                "raw": "{}",
            }

        with tempfile.TemporaryDirectory() as folder:
            for _ in range(2):
                with self.assertRaisesRegex(ValueError, "零推理"):
                    trial17.run(Path(folder), plan, digest, plan["models"], send)
            self.assertEqual(calls, [routes16.R1])

    def test_agent_rejects_reasoning_content_or_usage(self):
        for message, count in [
            ({"content": "{}", "reasoning": "scratch"}, 0),
            ({"content": "<think>scratch</think>{}"}, 0),
            ({"content": "{}"}, 5),
        ]:

            def send(route, body, message=message, count=count):
                return routes16.normalize(
                    route,
                    {
                        "model": route["model"],
                        "provider": "CoreWeave",
                        "choices": [{"message": message}],
                        "usage": {
                            "prompt_tokens": 50,
                            "completion_tokens": 10,
                            "completion_tokens_details": {"reasoning_tokens": count},
                        },
                    },
                )

            with self.assertRaisesRegex(ValueError, "检测到推理"):
                DecisionTransport(send)(routes16.GRANITE, [], 256)

    def test_opaque_action_ids_cannot_expand_consent(self):
        mapping = aliases("menu", ["pass", "friend2", "job3"])
        codes = {k: c for c, k in mapping.items()}
        self.assertEqual(mapping, aliases("menu", ["pass", "friend2", "job3"]))
        self.assertNotEqual(mapping, aliases("other", ["pass", "friend2", "job3"]))
        view = Presentation([], mapping, 1024)
        for bad in [
            '{"pick":"pass"}',
            '{"pick":null}',
            '{"pick":"111","pick":"222"}',
            '{"pick":123}',
        ]:
            with self.assertRaises(ValueError):
                view.decode(bad)
        for k in ("job3", "pass", "friend2"):
            raw = view.decode(encode({"pick": codes[k], "message": "你好"}))
            if k == "friend2":
                self.assertEqual(
                    validate(raw, mapping.values(), {}), ("friend2", "你好")
                )
            else:
                with self.assertRaises(ValueError):
                    validate(raw, mapping.values(), {})

    def test_full_world_replay(self):
        result = check(4, 15)
        self.assertTrue(result["完整状态重放一致"])
        self.assertEqual(result["失效回退"], 0)
        self.assertEqual(set(result["路由人数"].values()), {3})

    def test_account_privacy_and_questionnaire_noninterference(self):
        w = engine.create(10, 1704)
        p = w["people"][0]
        p.update(role="secret-role", group={"private": 1}, belief="no-echo")
        w["people"][1]["diary"] = [[0, 1, "记录", "secret-diary", None]]

        def respond(model, messages, budget):
            text = messages[1]["content"]
            self.assertNotIn(model, text)
            for hidden in (
                "profile",
                "satisfaction",
                "secret-role",
                "secret-diary",
                "no-echo",
                "private",
            ):
                self.assertNotIn(hidden, text)
            return first_visible(model, messages, budget)

        session = AgentSession(10, 1704, respond)
        engine.advance(w, decisions=session)
        for key in session.log:
            context = session.playback_context(key)
            seen = context["模型所见"]
            account = seen["本人账本"]
            self.assertEqual(
                account["期初"] + sum(account["今日收支"].values()), seen["现金"]
            )
            if "食材单价" in seen:
                for item in seen["选项"]:
                    if "预览" in item:
                        quote = item["预览"]
                        self.assertEqual(
                            quote["全额支付后"], seen["现金"] - quote["应付"]
                        )
        w["day"] = 180
        snapshot = fingerprint(w)
        inspector = measure17.Observer()
        inspector.collect(w, session, lambda *_: "{}")
        inspector.collect(w, session, lambda *_: self.fail("重复问卷"))
        self.assertEqual(len(inspector.responses), 50)
        self.assertEqual(inspector.summary(0)["问卷状态"], {"跳过": 5})
        self.assertIsNone(inspector.summary(0)["自评"])
        self.assertEqual(fingerprint(w), snapshot)
        self.assertEqual(
            measure17.score("情境1", encode({"profile": [1] * 9})), ("有效", [5] * 9)
        )
        self.assertEqual(measure17.score("满意度", '{"satisfaction":true}')[0], "无效")

    def test_long_horizon_and_first_partner_zero(self):
        w = engine.create(5)
        p = w["people"][1]
        p.update(partner=0, meet=None, sick=False, care_left=0, staff=[])
        schedule = Counter()
        for day in range(1, 1081):
            w["day"] = day
            p["sick"] = day % 2 == 0
            remember(w, p)
            schedule.update(k for k, _ in measure17.requests(w, p))
        self.assertEqual(schedule["满意度"], 36)
        self.assertEqual(sum(schedule.values()), 60)
        self.assertIn(w["people"][0]["name"], str(personal_memory(p)))
        self.assertLessEqual(len(p["milestones"]), 96)
        self.assertEqual(len(p["receipts"]), 7)

    def test_tool_previews_and_independent_bank(self):
        cases = bank17.bank()
        self.assertEqual(len({c["question"] for c in cases}), 180)
        self.assertTrue(
            {c["question"] for c in cases}.isdisjoint(
                c["question"] for c in bank16.bank()
            )
        )
        for i in range(20):
            for b in range(2):
                _, options, answer, previews = bank17.money(i, b)
                remaining = 6 + i % 7
                feasible = [
                    k
                    for k in options
                    if previews[k]["全额支付后"] >= remaining
                    and not previews[k]["现货缺口"]
                ]
                self.assertEqual(answer, feasible[-1])
                _, options, answer, previews = bank17.schedule(i, b)
                self.assertEqual(
                    answer, [k for k in options if previews[k]["距约定分钟"] >= 0][-1]
                )
        self.assertEqual(financial_preview(12, 4, 3, 2, 1)["全额支付后"], -1)
        for g in bank17.GROUPS[:4]:
            for b in range(2):
                self.assertEqual(
                    Counter(
                        c["answer"]
                        for c in cases
                        if c["variant"] == b and c["group"] == g
                    ),
                    dict.fromkeys("ABCD", 5),
                )

    def test_budgets_and_paired_treatment(self):
        plan = screen16.configuration()
        jobs = bank17.queue()
        self.assertEqual(Counter(j["arm"] for j in jobs), dict.fromkeys("ABCDE", 460))
        panel = {
            j["arm"]: j
            for j in jobs
            if j["case"] == "支付库存01甲" and j["mode"] == "标准"
        }
        self.assertEqual(panel["A"]["messages"], panel["C"]["messages"])
        self.assertEqual(panel["A"]["messages"], panel["D"]["messages"])
        self.assertNotEqual(panel["B"]["messages"], panel["C"]["messages"])
        for route in plan["models"]:
            body = trial17.request_body(route, panel["D"])
            if route["service"] == "SiliconFlow":
                self.assertEqual(body["thinking_budget"] + body["max_tokens"], 1536)
            elif route["thinking"]:
                self.assertEqual(body["max_tokens"], 1536)
            else:
                self.assertEqual(body["max_tokens"], 256)
            self.assertNotIn("mapping", body)

        def send(r, body):
            self.assertEqual(body["max_tokens"], 256)
            self.assertEqual(body["reasoning"], {"effort": "none"})
            return routes16.normalize(
                r,
                {
                    "model": r["model"],
                    "provider": "CoreWeave",
                    "choices": [{"message": {"content": "{}"}}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 5},
                },
            )

        adapter = DecisionTransport(send)
        self.assertEqual(adapter(plan["models"][2]["model"], [], 2048), "{}")
        self.assertEqual(adapter.usage["requests"], 1)
        first = next(j for j in jobs if j["arm"] == "E" and j["kind"] == "main")
        self.assertIsNone(
            trial17.run_job(
                plan["models"][2], first, lambda *_: {"raw": '{"pick":"A"}'}
            )["raw"]
        )
