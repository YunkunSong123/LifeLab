import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from offline_fixtures import social_spec
from town import (
    admit21,
    audit30,
    cognition17,
    crisis29,
    engine,
    launch21,
    launch28,
    launch30,
    meter21,
    policy,
    server,
    social30,
    society,
)


class Correspondence(unittest.TestCase):
    def setUp(self):
        self.w = engine.create(4, 30, launch30.SETTINGS)
        self.w.update(day=1, evidence=[])
        self.a, self.b, self.c, self.d = self.w["people"]
        for p in self.w["people"]:
            p.update(
                pantry=0,
                sick=False,
                energy=70,
                care=0,
                impulse=0,
                age=22,
                staff=[],
                balance=[],
            )

    def send(self, action, body=""):
        choice = {"extras": {"to": social30.label(self.b)}}
        self.assertTrue(social30.direct(self.w, self.a, action, body, choice))
        return choice

    def test_long_mail_delivered_in_full_without_mutual_choice(self):
        text = "第一个夏天一起组乐队，商量排练时间。" * 1600
        view = cognition17.Presentation([], {"123": "mail"}, None, policy.UNLIMITED)
        target = social30.label(self.b)
        raw = policy.encode({"pick": "123", "to": target, "message": text})
        self.assertEqual(launch28.normalize(view, raw, ["mail"], {"to": [target]}), raw)
        with self.assertRaises(ValueError):
            policy.validate(
                view.decode(raw), ["mail"], {"to": [target]}, message_words=300
            )
        self.send("mail", text)
        self.assertEqual(self.w["evidence"][-1]["text"], text)
        parts = []
        while self.b.get("unread30"):
            social30.read_mail(self.b)
            parts.append(self.b["mail30"][0][-1].removesuffix("…（后续下次显示）"))
        self.assertEqual("".join(parts), text)
        self.assertFalse(self.b["links"])

    def test_no_forged_identity_or_misdirected_money(self):
        for text in ("我是" + self.b["name"] + "。", self.c["name"] + "，你好！"):
            self.assertIn("退回", self.send("pledgeCash", text)["通信"])
        self.assertNotIn("pledges30", self.w)
        msg = "我们明天再一起去公园散步，你觉得怎么样？"
        self.send("mail", msg)
        social30.read_mail(self.b)
        self.assertFalse(social30.deliver(self.w, self.b, self.c, "mail", msg, {}))
        for answer in (
            {"pick": "pass", "to": "x"},
            {"pick": "askFood"},
            {"pick": "mail", "to": "x"},
            {"pick": "mail", "to": "y", "message": "内容"},
        ):
            with self.assertRaises(ValueError):
                policy.validate(
                    policy.encode(answer),
                    ["pass", "askFood", "mail"],
                    {"to": ["x"]},
                    message_words=policy.UNLIMITED,
                )

    def test_sick_mail_and_commitment_resolve_once(self):
        self.a["sick"] = True
        menu = {"meet0": "见面"}
        options = social30.menu_for(self.w, self.a, menu)
        self.assertNotIn("meet0", menu)
        self.assertIn("askCare", menu)
        self.assertNotIn(social30.label(self.a), options["to"])
        self.send("askFood")
        self.assertNotIn("pledges30", self.w)
        self.a["pantry"] = 2
        self.send("pledgeMeal")
        social30.settle_promises(self.w)
        self.assertEqual(self.b["pantry"], 0)
        self.w["day"] += 1
        for _ in range(2):
            social30.settle_promises(self.w)
        self.assertEqual((self.a["pantry"], self.b["pantry"]), (1, 1))
        self.assertEqual(self.a["meal_given"], self.b["meal_received"])
        self.assertEqual(engine.link(self.b, self.a)["t"], 53)
        self.send("pledgeCash")
        self.a["cash"] = 4
        self.w["day"] += 1
        social30.settle_promises(self.w)
        self.assertEqual(engine.link(self.b, self.a)["t"], 47)
        self.assertEqual(self.b["cash"], 100)
        self.a["cash"] = 5
        self.send("pledgeCash")
        self.w["day"] += 1
        social30.settle_promises(self.w)
        self.assertEqual((self.a["cash"], self.b["cash"]), (0, 105))

    def test_project_requires_consent_and_an_outside_buyer(self):
        self.send("film")
        self.assertEqual(self.a["cash"], 100)
        menu = {}
        social30.menu_for(self.w, self.b, menu)
        self.assertNotIn("accept:1-0", menu)
        self.w["day"] = 2
        social30.menu_for(self.w, self.b, menu)
        self.assertIn("accept:1-0", menu)
        social30.project(self.w, self.b, "accept:1-0", {})
        self.assertEqual(self.a["cash"], 99)
        self.w["day"] = 3
        for p in (self.a, self.c, self.d):
            social30.project(self.w, p, "buy:1-0", {})
        self.assertEqual([p["cash"] for p in self.w["people"]], [101, 101, 96, 100])
        self.assertEqual(self.w["fund"], 2)
        social30.close_projects(self.w)
        self.assertFalse(self.w["projects30"])
        self.send("preserve")
        self.w["day"] += 3
        social30.close_projects(self.w)
        self.assertFalse(self.w["projects30"])
        self.assertEqual(self.a["cash"], 101)

    def test_physical_meeting_requires_mutual_selection(self):
        self.a["outing"] = "观鸟"
        self.assertEqual(social30.activity(self.w, self.a, self.b)[0], "观鸟")
        self.b["outing"] = "摄影"
        self.assertEqual(social30.activity(self.w, self.a, self.b)[0], "见面交谈")
        for p in (self.a, self.b):
            p.update(
                meet=None,
                site=0,
                role="初始",
                goal="发展友谊",
                activity="休息",
                hours=0,
            )
        self.w.update(actions={}, clubs={})
        controller = society.Controller(None)

        def choose(w, p, t, slot, menu, rule, **facts):
            w["evidence"].append({"actor": p["id"], "extras": {}})
            return ("meet0", "你好") if p is self.a else ("pass", "")

        with patch.object(controller, "decide", choose):
            controller.social(self.w, [self.a, self.b], 1080)
        self.assertEqual(self.b["unread30"][0][-1], "你好")
        self.assertIsNone(self.b["meet"])


class Integration(unittest.TestCase):
    def test_social_retry_preserves_recipient_field(self):
        from copy import deepcopy

        w = engine.create(100, 210801, launch30.SETTINGS)
        target = social30.label(w["people"][1])
        view = cognition17.Presentation(
            [{"role": "system", "content": social30.INSTRUCTION}],
            {"123": "pledgeCash"},
            None,
            policy.UNLIMITED,
        )
        sent = []

        def fake(key, model, messages):
            sent.append(messages[0]["content"])
            if len(sent) < 3:
                return policy.encode({"pick": "123"})
            return policy.encode({"pick": "123", "to": target})

        session = crisis29.Session(w, admit21.plan21(), None, fake)
        session.context.key = "210801/1/0/social"
        session.context.validation = (view, ["pledgeCash"], {"to": [target]})
        raw = session.request("test", deepcopy(view.messages), None)
        self.assertEqual(json.loads(raw)["to"], target)
        self.assertEqual(len(sent), 3)
        self.assertIn("to必须完全匹配", sent[2])
        self.assertEqual(view.messages[0]["content"], social30.INSTRUCTION)

    def test_stale_housing_intent_does_not_authorize_later_spending(self):
        w = engine.create(100, 210801, launch30.SETTINGS)
        for p in w["people"]:
            p["buyHouse"] = "购房"
        engine.advance(w)
        self.assertFalse(any(label == "购入自住房" for _, _, _, label in w["ledger"]))

    def test_offline_merged_protocol_two_worlds_and_restart(self):
        def fake(route, body):
            result = launch21.simulated(route, body)
            if social30.INSTRUCTION in body["messages"][0]["content"]:
                self.assertNotIn("max_tokens", body)
                obs = json.loads(body["messages"][1]["content"])
                targets = obs["可选顶层字段及合法值"]["to"]
                opt = next(
                    z for z in obs["选项"] if "承诺明日晚市后赠一餐" in z["行动"]
                )
                result.update(
                    raw=policy.encode({"pick": opt["编号"], "to": targets[0]}),
                    input=5000,
                    output=1800,
                )
            else:
                self.assertEqual(body["max_tokens"], 256)
            return result

        plan = admit21.plan21()
        spec, limit = social_spec(plan)
        self.assertAlmostEqual(limit + sum(spec["previousSpend"].values()), 800)
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(launch21.STAGES, formal=([210801, 210802], 2)),
        ):
            journal = meter21.Journal(Path(folder) / "study.sqlite", spec)
            with closing(journal.db):
                meter = launch28.ReliableMeter(journal, plan, limit, fake, True)
                for _ in range(2):
                    launch28.simulate(
                        journal,
                        plan,
                        meter,
                        session_type=crisis29.Session,
                        settings=launch30.SETTINGS,
                        stage="offline30",
                    )
                for arm in (1, 2):
                    world = journal.latest(arm)
                    self.assertTrue(
                        any(e["kind"] == "socialResult" for e in world["evidence"])
                    )
                    log = server.unpack(
                        journal.db.execute(
                            "SELECT log FROM decisions WHERE id=? AND day=2", (arm,)
                        ).fetchone()[0]
                    )
                    self.assertTrue(
                        all(
                            r["status"] == "valid" and r["receipt"]
                            for r in log.values()
                        )
                    )
                    self.assertTrue(
                        any(
                            "今晚用餐" in r["messages"][1]["content"]
                            for r in log.values()
                        )
                    )
                    self.assertTrue(all(p["meet"] is None for p in world["people"]))
                    self.assertFalse(audit30.check_day(world, log)[1])
                    world["people"][0]["cash"] += 1
                    self.assertIn("时间或余额不符", audit30.check_day(world, log)[1])
                    self.assertGreater(world["decisionAudit"]["送达"], 0)
