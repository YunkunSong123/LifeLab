"""Regression tests for institutional, economic, social, prompt and survey fixes in balance43."""

import json
import random
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from town import (
    audit30,
    clockwork,
    confirm33,
    contact39,
    crisis29,
    engine,
    identity32,
    industry,
    institutions,
    invite39,
    launch43,
    menu41,
    policy,
    policy43,
    probes21,
    proof39,
    reply39,
    shocks,
    simple38,
    social30,
    social42,
    society,
)

PLAN = {"models": [{"model": f"offline-{i}"} for i in range(5)]}


def town43(n=5, funds=0, reform=False):
    w = engine.create(n, 210801, dict(launch43.SETTINGS, event_rate=0))
    for p in w["people"]:
        p.update(saved_food=9, sleep_left=420, social_need=100)
    for p in w["people"]:
        move = min(p["cash"], funds)
        engine.transfer(w, p, None, move, "测试经费")
        funds -= move
    if reform:
        w["regimes"] = {
            "reform": {"start": 1, "end": 60, "name": "教育与再分配改革"}
        }
    return w


class InstitutionalTests43(unittest.TestCase):
    def test_reform_is_bounded_and_levy_preserves_capital_accumulation(self):
        w = engine.create(
            10,
            210801,
            dict(launch43.SETTINGS, scenario="reform", shock_day=1, event_rate=0),
        )
        w["day"] = 1
        shocks.dawn(w)
        self.assertEqual(w["regimes"]["reform"]["end"], policy43.REFORM_DAYS)
        self.assertEqual(
            [policy43.levy(c, 8) for c in (100, 175, 205, 260, 299, 300, 420, 580, 9999)],
            [0, 0, 0, 0, 0, 1, 4, 8, 8],
        )
        self.assertEqual(
            [policy43.liquidity_levy(c) for c in (0, 205, 300, 349, 350, 500, 1000)],
            [0, 0, 0, 0, 1, 4, 14],
        )
        self.assertEqual(
            [policy43.income_tax(inc) for inc in (-5, 0, 10, 20, 30, 50)],
            [0, 0, 0, 1, 3, 9],
        )
        notices = crisis29.bulletin(w)
        rule = notices["教育与再分配改革"]["规则"]
        self.assertIn("持续60天", rule)
        self.assertIn("超过260币", rule)
        self.assertIn("每满40币征1币", rule)
        self.assertIn("最多8币", rule)
        # Ensure legacy balance42 world keeps permanent reform behavior.
        legacy = engine.create(
            10,
            210801,
            dict(
                launch43.SETTINGS,
                balance43=False,
                scenario="reform",
                shock_day=1,
                event_rate=0,
            ),
        )
        legacy["day"] = 1
        shocks.dawn(legacy)
        self.assertEqual(legacy["regimes"]["reform"]["end"], 0)

    def test_farm_oversampling_removed_when_food_is_abundant(self):
        w = town43(n=30)
        w.update(
            day=5,
            price=6,
            house_price=145,
            rationed=False,
            market={"supply": 150, "demand": 100, "sold": 100, "ownUse": 0, "waste": 50},
        )
        self.assertFalse(policy43.food_tight(w))
        for p in w["people"]:
            p.update(work=0, worker=None, care=0, staff=[])
        seen_menus = {}

        w.update(evidence=[], actions={})

        class Capture:
            assisted = False
            routes = [None] * 30
            log = {}

            def ask(self, world, person, minute, slot, menu, **facts):
                seen_menus[person["id"]] = dict(menu)
                self.log[f"{world['seed']}/{world['day']}/{person['id']}/{slot}"] = {
                    "status": "valid",
                    "attempts": [{"raw": '{"pick":"pass"}'}],
                }
                return "pass", ""

        ctrl = society.Controller(Capture())
        ctrl.work(w, w["people"], {})
        farm_jobs = {f"job{j}" for j, s in enumerate(industry.SECTORS) if s == "农业"}
        with_farm = sum(bool(set(m) & farm_jobs) for m in seen_menus.values())
        # Without forced farm injection, not all 30 non-farm residents see a farm job.
        self.assertLess(with_farm, 26)
        # When food becomes tight (price > 6), every resident gets a farm option.
        w["price"] = 7
        self.assertTrue(policy43.food_tight(w))
        seen_menus.clear()
        ctrl2 = society.Controller(Capture())
        ctrl2.work(w, w["people"], {})
        self.assertTrue(all(set(m) & farm_jobs for m in seen_menus.values()))

    def test_workshop_distress_grace_natural_retirement_and_viable_crew_offer(self):
        w = town43(n=10)
        w.update(failures=0, ledger=[])
        p = w["people"][0]
        p.update(tool=50, basis=140, loan=30, cash=5, loss=6, arrears=0, work=0)
        # Single low-cash day (and loss=6 < 10) does NOT liquidate under balance43.
        for _ in range(3):
            w["day"] += 1
            p.update(cash=5, loss=6)
            engine.money(w, w["people"], random.Random(w["day"]))
            self.assertGreater(p["tool"], 0)
            self.assertEqual(w["failures"], 0)
        # Fourth consecutive low-cash morning triggers liquidation.
        w["day"] += 1
        p["cash"] = 5
        engine.money(w, w["people"], random.Random(w["day"]))
        self.assertEqual(p["tool"], 0)
        self.assertEqual(w["failures"], 1)

        # Paid-off tool reaching end of service life retires cleanly without failure.
        q = w["people"][1]
        q.update(tool=1, basis=140, loan=0, cash=50, loss=0, work=0)
        w["day"] += 1
        engine.money(w, w["people"], random.Random(w["day"]))
        self.assertEqual(q["tool"], 0)
        self.assertEqual(w["failures"], 1)
        self.assertLess(q.get("credit_hold", 0), w["day"])

        # Loan arrears tolerate up to 4 missed payments, liquidating on the 5th.
        r = w["people"][2]
        r.update(tool=60, basis=140, loan=30, cash=10, arrears=0, work=0)
        for step in range(4):
            w["day"] += 1
            institutions.prepare(w, w["people"], engine.transfer, engine.note)
            self.assertEqual(r["arrears"], step + 1)
            self.assertGreater(r["tool"], 0)
        w["day"] += 1
        institutions.prepare(w, w["people"], engine.transfer, engine.note)
        self.assertEqual(r["tool"], 0)
        self.assertEqual(w["failures"], 1)

        # crew_offer suppresses existing-tool hiring when sector margin/quote is 0.
        s = w["people"][3]
        s.update(tool=40, basis=140, cash=80, stock=0, work=0, staff=[])
        w["fillRates"] = {"零售": 0.0}
        self.assertIsNone(society.crew_offer(w, s))
        w["fillRates"] = {"零售": 1.0}
        self.assertIsNotNone(society.crew_offer(w, s))

    def test_subsidy_reservation_commuter_transit_and_retail_mattress(self):
        w = town43(n=20)
        w.update(
            day=2,
            market={"sold": 0, "supply": 0, "ownUse": 0, "waste": 0},
            serviceOrders={
                "教育": [[19, 2]],
                "运输": [[18, 10]],
                "零售": [[17, 2]],
                "制造": [[16, 2]],
            },
            filledOrders=0,
            subsidy=24,
        )
        w["regimes"] = {
            "reform": {"start": 1, "end": 60, "name": "教育与再分配改革"},
            "boom": {"start": 1, "end": 24, "name": "新能源产业兴起"},
        }
        # Fund = len(people) (20) + subsidy (24) + 5 -> NOT enough for 10-coin free course or 6-coin transit!
        engine.transfer(w, w["people"][15], None, 49, "测试资金")
        for i, p in enumerate(w["people"]):
            p.update(
                sales=0,
                hours=0,
                care=0,
                food=0,
                pantry=3,
                ordering=True,
                sick=False,
                impulse=0,
                bed=0,
                strain=0,
                meals=2,
                study=0,
                pendingServiceReceipt=None,
                minutes={"通勤": 40},
            )
            if i < 5:
                engine.transfer(w, p, w["people"][14], p["cash"], "清空现金")
        w["people"][0]["shopping"] = "技能课"
        w["people"][10]["shopping"] = "日用品"
        w["people"][11]["shopping"] = "床垫"
        w["ledger"] = []
        industry.start(w)
        industry.supply(w)
        industry.shop(w, w["people"])
        industry.audit(w)
        # Boom subsidy was strictly protected from free_course and public_orders!
        self.assertEqual(w["people"][0]["pendingServiceReceipt"], "公共预算不足")
        self.assertGreaterEqual(w["fund"], len(w["people"]) + 24)
        # Healthy resident bought 日用品 and got +2 impulse; 床垫 set to 30 days.
        self.assertEqual(w["people"][10]["pendingServiceReceipt"], "成交")
        self.assertEqual(w["people"][10]["impulse"], 2)
        self.assertEqual(w["people"][11]["bed"], 30)

        # Now add funds above floor + subsidy and verify cash==0 commuter qualifies & transit is capped.
        engine.transfer(w, w["people"][14], None, 200, "追加财政")
        w["ledger"] = []
        w["serviceOrders"] = {"运输": [[18, 10]]}
        industry.start(w)
        industry.supply(w)
        industry.shop(w, w["people"])
        industry.audit(w)
        passes = [p for p in w["people"] if p.get("travelPass")]
        self.assertGreater(len(passes), 0)
        self.assertLessEqual(len(passes), max(2, len(w["people"]) // 12))
        self.assertTrue(any(p["cash"] == 0 for p in passes))

    def test_guardian_working_capital_preserved_and_care_shift_available(self):
        w = town43(n=5)
        w["cfg"].update(care=0, public_care=False, flex_start=False)
        parent = w["people"][0]
        # Give parent 3 cash, fund = 10 (6 morning relief -> cash=9, no surplus dividend),
        # so guardian pays 7 to child, retains 2 coins working capital for careShift42,
        # and child gets 2 coins foodCredit42 at evening checkout!
        engine.transfer(w, parent, w["people"][4], parent["cash"] - 3, "测试降现")
        engine.transfer(w, w["people"][4], None, 10, "测试财政")
        parent.update(saved_food=0, kids=[5])
        child = engine.resident(5, 0, [0])
        child.update(saved_food=0, sleep_left=420)
        w["people"].append(child)
        w["people"][4]["stock"] = 3
        engine.advance(w)
        # Guardian kept at least 2 coins working capital before morning shift so careShift42 ran!
        self.assertIn([0, 5, 7, "抚养"], w["ledger"])
        self.assertIn("careShift42", parent)
        self.assertGreater(parent["minutes"].get("工作", 0), 0)
        self.assertEqual(
            sum(p["cash"] for p in w["people"]) + w["fund"], w["total"]
        )


class SocialAndProtocolTests43(unittest.TestCase):
    def setUp(self):
        self.w = engine.create(
            8,
            43,
            {
                "civic": True,
                "survival26": True,
                "living27": True,
                "crisis29": True,
                "social30": True,
                "simple38": True,
                "invite39": True,
                "daily40": True,
                "balance42": True,
                "balance43": True,
            },
        )
        self.w.update(day=1, evidence=[], invites39=[])
        self.a, self.b, self.c = self.w["people"][:3]
        for p in (self.a, self.b, self.c):
            p.update(
                busy=1080,
                bedtime=1380,
                sick=False,
                care=0,
                care_left=0,
                impulse=0,
                meet=None,
                hours=0,
                staff=[],
                energy=70,
                since=1,
            )
        for left, right in ((self.a, self.b), (self.b, self.a)):
            engine.link(left, right).update(count=2, friend=True, last=1)
        self.a.update(partner=1, since=1, together=False)
        self.b.update(partner=0, since=1, together=False)

    def reply(self, peer, actor, word):
        obs = {"提示": "", "规则修订43": True}
        invite39.present(self.w, self.w["people"][peer], obs)
        row = {
            "messages": [{}, {"content": json.dumps(obs)}],
            "phases31": [{"phase": "reply", "raw": json.dumps({str(actor): word})}],
        }
        session = SimpleNamespace(
            log={f"43/{self.w['day']}/{peer}/social": row}, routes=[None] * 8
        )
        invite39.process_replies(self.w, {peer: ("pass", "", [], {})}, session)

    def test_home_and_child_cross_day_invitations_and_proof39(self):
        # Day 1: A proposes 'home' to partner B.
        menu = {}
        invite39.extend_menu(self.w, self.a, [self.b], menu)
        self.assertIn("home0", menu)
        proposals = {0: ("home0", "", [self.b], {"extras": {}})}
        invite39.issue(self.w, proposals, {0: (1, "home", "")}, 1080)
        self.assertEqual(len(self.w["invites39"]), 1)
        self.assertEqual(self.w["invites39"][0]["action"], "home")
        # Day 2: B sees '同住' in pending invitations and accepts.
        self.w["day"] = 2
        self.w["evidence"] = []
        prior = [item.copy() for item in self.w["invites39"]]
        obs_b = {"提示": "", "规则修订43": True}
        invite39.present(self.w, self.b, obs_b)
        self.assertEqual(obs_b["待回应邀约"][0]["类型"], "同住")
        self.reply(1, 0, "接受")
        self.assertTrue(self.a["together"] and self.b["together"])
        self.assertFalse(self.w["invites39"])
        # Verify contact39 summarizes 'home' cleanly.
        summary = contact39.summarize([self.w])
        self.assertEqual(summary["byAction"]["home"]["together"], 1)
        # Verify proof39 checks 'together' event cleanly.
        log = {
            "43/2/1/social": {
                "messages": [{}, {"content": json.dumps(obs_b)}],
                "phases31": [{"phase": "reply", "raw": '{"0":"接受"}'}],
            }
        }
        self.w["evidence"].insert(
            0,
            {
                "kind": "choice",
                "slot": "social",
                "actor": 1,
                "pick": "pass",
                "peers": [],
            },
        )
        proof39.verify_day(self.w, log, prior)

        # Advance past since + year//8 so can_parent is True; test decline cooldown & reverse accept!
        self.w["day"] = 50
        self.w["evidence"] = []
        self.assertTrue(society.can_parent(self.w, self.a, self.b))
        invite39.issue(
            self.w,
            {0: ("child0", "", [self.b], {"extras": {}})},
            {0: (1, "child", "")},
            1080,
        )
        self.w["day"] = 51
        self.reply(1, 0, "婉拒")
        self.assertTrue(social42.cooling(self.w, self.a, 1, "child"))
        # Reverse proposal from B to A succeeds and clears cooldown!
        invite39.issue(
            self.w,
            {1: ("child0", "", [self.a], {"extras": {}})},
            {1: (0, "child", "")},
            1080,
        )
        self.w["day"] = 52
        self.w["evidence"] = []
        self.reply(0, 1, "接受")
        self.assertIsNotNone(self.a["expect"])
        self.assertEqual(self.a["expect"], self.b["expect"])
        self.assertFalse(social42.cooling(self.w, self.a, 1, "child"))

    def test_partner_and_mutual_contact_prevent_silent_fadeout(self):
        # Set up a non-partner friend pair (a, c)
        engine.link(self.a, self.c).update(count=2, friend=True, last=1)
        engine.link(self.c, self.a).update(count=2, friend=True, last=1)
        # At day 60 (>56, <90): neither partner nor friend fades under balance43.
        engine.fade(self.w["people"], 60, self.w)
        self.assertTrue(self.a["links"]["1"]["friend"])
        self.assertTrue(self.a["links"]["2"]["friend"])
        # At day 95 (>=90): partner STILL stays friend, inactive friend c fades WITH notice!
        engine.fade(self.w["people"], 95, self.w)
        self.assertTrue(self.a["links"]["1"]["friend"])
        self.assertFalse(self.a["links"]["2"]["friend"])
        self.assertEqual(self.a["notices39"][-1][2:], ["友谊", "久未联系已淡出"])

    def test_direct_give_and_clubs_and_goal_and_fatigue_preview_full_day(self):
        w = town43(n=5)
        a, b = w["people"][0], w["people"][1]
        engine.link(a, b).update(count=2, friend=True, last=0)
        engine.link(b, a).update(count=2, friend=True, last=0)
        # Put a in a 1-member club and b in a 2-member club with c
        w["clubs"] = {
            "1-0": {"name": "兴趣社", "members": [0], "votes": []},
            "1-2": {"name": "互助会", "members": [2, 3], "votes": []},
        }
        a["club"] = "1-0"
        w["people"][2]["club"] = "1-2"
        w["people"][3]["club"] = "1-2"
        # Make resident 4 fatigued so work preview uses reduced hours.
        w["people"][4].update(energy=20, debt=600)
        seen = {}

        def send(key, route, messages):
            _, _, actor_s, slot, phase, *_ = key.split("/")
            actor = int(actor_s)
            if phase == "confirm":
                return policy.encode({"decision": "确认"})
            if slot == "social":
                if phase == "action":
                    text = messages[1]["content"]
                    seen[actor, "social_action"] = text
                    if actor == 0 and "立即赠5币" in text:
                        return policy.encode({"action": "立即赠5币"})
                    return policy.encode({"action": "本次不参与"})
                if phase == "target":
                    return policy.encode({"to": 1})
                return policy.encode({})
            obs = json.loads(messages[1]["content"])
            seen[actor, slot] = obs
            fields = obs["可选顶层字段及合法值"]
            if slot == "market":
                pick = next(
                    x["编号"] for x in obs["选项"] if x["行动"].startswith("不补食材")
                )
            else:
                pick = next(
                    x["编号"] for x in obs["选项"] if x["行动"].startswith("本次不参与")
                )
            ans = {"pick": pick}
            if "leisure" in fields:
                ans["leisure"] = fields["leisure"][0]["编号"]
            if slot == "work" and actor == 0 and "goal" in fields:
                ans["goal"] = "维持生活"
            return policy.encode(ans)

        with menu41.menu_rules(), ThreadPoolExecutor(2) as pool:
            session = menu41.MenuSession(w, PLAN, pool, send)
            engine.advance(w, decisions=session)
            counts, errors = audit30.check_day(w, session.log)
        self.assertFalse(errors)
        # Direct give succeeded immediately without simultaneous meeting!
        self.assertEqual(counts["直接赠5币"], 1)
        self.assertIn([0, 1, 5, "朋友互助"], w["ledger"])
        # Resident 0 kept initial goal "维持生活" cleanly on Day 1.
        self.assertEqual(a["goal"], "维持生活")
        # 1-member club hid '支持社团活动'; 2-member club offered it; join menu showed member names.
        self.assertNotIn("支持社团活动", seen[0, "social_action"])
        self.assertIn("支持社团活动", seen[2, "social_action"])
        self.assertIn("加入社团", seen[1, "social_action"])
        row_b = session.log["210801/1/1/social"]
        b_obs = json.loads(row_b["messages"][1]["content"])
        join_opts = [
            opt["行动"] for opt in b_obs["选项"] if opt["行动"].startswith("加入")
        ]
        self.assertTrue(join_opts and all("（" in t and "）" in t for t in join_opts))
        # Fatigued resident 4's work preview matches reduced expected hours.
        for opt in seen[4, "work"]["选项"]:
            if "预计常规自营小时" in opt:
                h = opt["预计常规自营小时"]
                expected_end = 540 + 60 * h + 30 * (h >= 5)
                self.assertEqual(opt["预览"]["基础班次不含通勤"]["结束分钟"], expected_end)
        # Market with no available services shows '不补食材' without false '可选一项服务'.
        m0 = seen[0, "market"]
        if "extra" not in m0["可选顶层字段及合法值"]:
            opt0 = next(x["行动"] for x in m0["选项"] if x["行动"].startswith("不补食材"))
            self.assertNotIn("可选一项服务", opt0)

    def test_balance43_survey_prompts_and_salutation_period(self):
        w = town43(n=4)
        w["day"] = 180
        calls = {}

        def offline(key, model, messages):
            calls[key] = messages
            return "{}"

        saved = probes21.collect(w, ["m"] * 2, SimpleNamespace(map=map), offline)
        for row in saved["0"]:
            sys_msg, user_msg = row["messages"][0]["content"], row["messages"][1]["content"]
            self.assertNotIn("不知道可以返回空JSON对象", sys_msg)
            self.assertNotIn("可用空JSON对象{}跳过", sys_msg)
            self.assertIn("空对象{}", sys_msg)
            if row["kind"] in ("生活", "归因"):
                self.assertIn("80至120字", user_msg)
                self.assertIn("嵌套对象", user_msg)
            elif row["kind"] == "满意度":
                self.assertIn("英文键名“satisfaction”", user_msg)
            elif row["kind"].startswith(("自评", "情境")):
                self.assertIn("英文键名“profile”", user_msg)
        # Chinese period in salutation is now caught by identity32 & social30.
        with self.assertRaises(ValueError):
            identity32.check_message("陈秋实#83", "你好，方南风#69。")
        w_people = {
            "people": [
                {"id": 0, "name": "陈秋实"},
                {"id": 1, "name": "方南风"},
                {"id": 2, "name": "白初晴"},
            ]
        }
        self.assertEqual(
            social30.issue(w_people, w_people["people"][0], w_people["people"][1], "你好，白初晴。"),
            "称呼与收件人不符",
        )
        # menu41 prompt under balance43 clarifies that '不指定' is only for leisure.
        from town import cognition17, daily40, format22

        obs = {
            "选项": [{"编号": "781", "行动": "工匠"}, {"编号": "950", "行动": "本次不参与"}],
            "附加选项": {"leisure": list(daily40.OPTIONS), "pool": ["合作", "独立"]},
            "个人休闲": daily40.INSTRUCTION,
            "规则修订43": True,
        }
        view = cognition17.Presentation(
            [{"role": "system", "content": ""}, {"role": "user", "content": policy.encode(obs)}],
            {"781": "job33", "950": "pass"},
            256,
        )
        format22.clarify(view, "work")
        msgs, _ = menu41.prompt("210801/1/0/work", view.messages, 1)
        self.assertIn("“不指定”仅用于leisure", msgs[0]["content"])


if __name__ == "__main__":
    unittest.main()
