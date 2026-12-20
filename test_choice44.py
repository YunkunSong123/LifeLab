"""Regressions missed by direct menu tests and rule-only long runs."""

import json
import re
import tempfile
import unittest
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from test_balance43 import PLAN, town43
from town import (
    audit30, batch21, choice44, confirm33, engine, industry, invite39,
    launch44, menu41, policy, policy43, probes21, proof39, reply39,
    report44, settle35, simple38, social30, society,
)


def fresh(n=5):
    world = town43(n=n)
    world["cfg"]["choice44"] = True
    return world


def run_day(world, send):
    prior = deepcopy(world.get("invites39", []))
    with menu41.menu_rules(), ThreadPoolExecutor(2) as pool:
        session = menu41.MenuSession(world, PLAN, pool, send)
        engine.advance(world, decisions=session)
        proof39.verify_day(world, session.log, prior)
        _, errors = audit30.check_day(world, session.log)
        if errors:
            raise AssertionError(errors)
        return session.log


def daily_answer(obs, title):
    code = next(item["编号"] for item in obs["选项"] if item["行动"].startswith(title))
    answer = {"pick": int(code)}
    fields = obs["可选顶层字段及合法值"]
    if "leisure" in fields:
        answer["leisure"] = int(fields["leisure"][0]["编号"])
    return policy.encode(answer)


class ClosedDays(unittest.TestCase):
    def test_previous_supply_reaches_both_work_paths(self):
        farms = {f"job{i}" for i, sector in enumerate(industry.SECTORS) if sector == "农业"}
        for supply, model in ((115, False), (114, False), (150, True)):
            world = fresh(40)
            if model:
                engine.advance(world)
                world["market"].update(supply=supply, demand=100)
                world.update(price=6, rationed=False)
            else:
                world.update(day=5, price=6, market={"supply": supply, "demand": 100})
            for p in world["people"]:
                p["work"] = 0

            def send(key, route, messages):
                if "/reply" in key:
                    return "{}"
                if "/social/" in key:
                    return '{"action":"本次不参与"}'
                return daily_answer(json.loads(messages[1]["content"]), "本次不参与")

            if model:
                run_day(world, send)
            else:
                engine.advance(world)
            menus = [
                e["menu"] for e in world["evidence"]
                if e["kind"] == "choice" and e["slot"] == "work"
            ]
            self.assertEqual(world["previousFood43"], {"supply": supply, "demand": 100})
            self.assertGreater(len(menus), 30)
            self.assertEqual(all(farms.intersection(menu) for menu in menus), supply < 115)
            self.assertTrue(any(farms.intersection(menu) for menu in menus))

    def test_after_tax_pay_never_drops_even_in_reform(self):
        for reform in (True, False):
            taxes = [policy43.income_tax(i, reform=reform) for i in range(601)]
            self.assertTrue(all(b - a in (0, 1) for a, b in zip(taxes, taxes[1:])))
            world = town43(reform=reform)
            engine.advance(world)
            person = world["people"][0]
            for income in (10, 15, 30, 35, 36, 37, 40, 90):
                person.update(
                    coop=None, worker=None, staff=[], sales=income, paid=0, cash=150,
                    input_cost=0, balance=[], hours=0, away=False,
                )
                engine.close_books(world, [person])
                paid = -sum(
                    v for k, v in person["balance"] if k in ("税费", "累进附加税")
                )
                self.assertEqual(paid, taxes[income])
        self.assertEqual([policy43.income_tax(i) for i in (36, 37)], [4, 5])

    def test_guardian_floor_checks_moment_of_transfer(self):
        world = fresh()
        world.update(evidence=[], ledger=[[0, 1, 4, "抚养"], [None, 0, 9, "补发"]])
        world["people"][0]["start"] = 5
        errors = Counter()
        policy43.check_day(world, {}, {}, Counter(), errors)
        self.assertEqual(errors["抚养支出动用监护人开工底金"], 1)
        world["people"][0]["start"] = 6
        errors.clear()
        policy43.check_day(world, {}, {}, Counter(), errors)
        self.assertFalse(errors)

    def test_takeaway_hidden_without_food_during_real_market(self):
        world = fresh(20)
        for p in world["people"]:
            p.update(saved_food=0, work=3)
        offers = []

        def send(key, route, messages):
            _, _, actor, slot, *_ = key.split("/")
            if slot == "social":
                return '{"action":"本次不参与"}'
            obs = json.loads(messages[1]["content"])
            if slot == "work":
                jobs = [x["行动"] for x in obs["选项"] if "餐饮每份" in x["行动"]]
                title = jobs[0] if jobs and int(actor) < 3 else "本次不参与"
                return daily_answer(obs, title)
            offers.append([item["选项"] for item in obs["可选顶层字段及合法值"].get("extra", [])])
            return daily_answer(obs, "不补食材")

        run_day(world, send)
        self.assertEqual(world["market"]["supply"], 0)
        self.assertGreater(world["industry"]["餐饮"]["supply"], 0)
        self.assertEqual(len(offers), 20)
        self.assertFalse(any("外卖" in offered for offered in offers))

    def test_reading_alone_does_not_renew_friendship(self):
        world = fresh()
        world.update(day=88, evidence=[])
        a, b = world["people"][:2]
        for p, q in ((a, b), (b, a)):
            engine.link(p, q).update(friend=True, count=2, last=1)
        social30.deliver(world, a, b, "mail", "问候", {})
        world["day"] = 89
        invite39.remember_page(world, b)
        social30.read_mail(b)
        self.assertEqual(b["contacts39"]["0"], 89)
        world["day"] = 90
        social30.deliver(world, a, b, "mail", "问候", {})
        self.assertEqual(a["links"]["1"]["last"], 1)
        social30.deliver(world, b, a, "mail", "关心", {})
        self.assertEqual(a["links"]["1"]["last"], 90)
        self.assertEqual(b["links"]["0"]["last"], 90)

    def test_gifts_and_both_referrals_are_explicit_and_revocable(self):
        original = batch21.BatchController.social

        def employer_window(controller, world, available, minute):
            # Expose both employer-only actions for this window in both batch passes.
            employer = world["people"][0]
            prior = employer["staff"]
            employer["staff"] = [3]
            try:
                return original(controller, world, available, minute)
            finally:
                employer["staff"] = prior

        for title in ("立即赠5币", "引荐工作", "分享用工消息"):
            for decision in ("确认", "撤回"):
                with self.subTest(title=title, decision=decision):
                    world = fresh()
                    a, b = world["people"][:2]
                    for p, q in ((a, b), (b, a)):
                        engine.link(p, q).update(count=2, friend=True, last=0)
                    initial = deepcopy(world)
                    confirmations = []

                    def send(key, route, messages):
                        _, _, actor, slot, phase, *_ = key.split("/")
                        text = messages[1]["content"]
                        if phase == "confirm":
                            confirmations.append(text)
                            return policy.encode({"decision": decision})
                        if slot != "social":
                            return daily_answer(json.loads(text), "本次不参与")
                        if phase == "target":
                            return '{"to":1}'
                        action = title if actor == "0" else "本次不参与"
                        code = re.search(r"(?m)^(\d{2}) 【" + action + "】", text)
                        return policy.encode({"action": int(code.group(1))})

                    with patch.object(batch21.BatchController, "social", employer_window):
                        log = run_day(world, send)
                    self.assertEqual(len(confirmations), 1)
                    self.assertNotIn("如果这次见面", confirmations[0])
                    self.assertIsNone(a["meet"])
                    self.assertFalse(settle35.trace(initial, [(world, log)])["errors"])
                    gifts = [line for line in world["ledger"] if line[3] == "朋友互助"]
                    sent = decision == "确认"
                    self.assertEqual(
                        gifts, [[0, 1, 5, "朋友互助"]] if sent and title == "立即赠5币" else []
                    )
                    self.assertEqual(
                        b.get("leads43", []), [0] if sent and title != "立即赠5币" else []
                    )
                    if b.get("leads43"):
                        b["leads43"].clear()
                        self.assertIn("工作引荐与授权或生效名单不符", audit30.check_day(world, log)[1])


class NumberedAnswers(unittest.TestCase):
    def test_single_choice_is_explicit_and_arrays_never_select_the_first_item(self):
        original = [
            {"role": "system", "content": ""},
            {"role": "user", "content": policy.encode({
                "可选顶层字段及合法值": {"leisure": [], "pool": ["独立", "合作"]},
                "选项": [{"编号": s} for s in ("156", "369", "701")],
            })},
        ]
        leisure = {"68": "阅读", "39": "游戏"}
        for attempt in (1, 2, 3, 8):
            messages, books = choice44.daily_prompt("test", original, leisure, attempt)
            self.assertIn("单选", messages[0]["content"])
            self.assertIn("禁止数组", messages[0]["content"])
            self.assertNotIn("三位编号", messages[0]["content"])
            self.assertNotIn("两位编号", messages[0]["content"])
            self.assertIn("只输出答案JSON", json.loads(messages[1]["content"])["请作答"])
            wrong = {"pick": [156, 369, 701], "leisure": [68, 39]}
            answer = choice44.daily_reply(policy.encode(wrong), {**books, "leisure": leisure})
            self.assertEqual(json.loads(answer), wrong)
            with self.assertRaises(ValueError):
                policy.validate(answer, ["156", "369", "701"], {"leisure": list(leisure.values())})

    def test_retry_and_original_trial_share_a_single_spending_limit(self):
        old = {"previousSpend": {"formal34": 157.657782528, "probe44": 0.239599224}}
        self.assertEqual(launch44.remaining_trial_budget(old), 2.760400776)
        self.assertEqual(launch44.trial_spec(old)["cap"], 2.760400776)
        old["previousSpend"]["probe44b"] = 0.895450248
        self.assertEqual(launch44.trial_spec(old)["cap"], 1.864950528)

    def test_blank_outing_is_optional_but_people_and_actions_stay_mandatory(self):
        roster = {46: "居民#46"}
        menu = {
            "groups": {"meet": {"居民#46": "753"}, "mail": {"居民#46": "524"}},
            "outings": ["阅读"],
            "codes44": {"outing": {"23": "阅读"}, "act": {"57": "关心"}},
        }
        for raw in ('{"to":[46],"outing":null}', '{"to":46}'):
            self.assertEqual(simple38.select(menu, "meet", {}, roster, raw), {"pick": "753"})
        mail = simple38.select(menu, "mail", {}, roster, '{"to":[46],"act":57,"mood":null}')
        self.assertEqual(mail, {"pick": "524", "to": "居民#46", "message": "关心"})
        for key, raw in (
            ("meet", '{"to":null,"outing":null}'),
            ("meet", '{"to":47,"outing":null}'),
            ("meet", '{"to":46,"outing":99}'),
            ("mail", '{"to":46,"act":null}'),
            ("mail", '{"to":46,"act":57,"mood":99}'),
            ("give", '{"to":46,"outing":null}'),
        ):
            with self.assertRaises(ValueError):
                simple38.select(menu, key, {}, roster, raw)

    def test_misplaced_code_retries_same_menu_and_replays_wire_answers(self):
        world = fresh()
        shown = []

        def send(key, route, messages):
            if "/social/" in key:
                return '{"action":"本次不参与"}'
            obs = json.loads(messages[1]["content"])
            raw = daily_answer(obs, "本次不参与")
            if "/0/work/" not in key:
                return raw
            fields = obs["可选顶层字段及合法值"]
            shown.append(fields)
            answer = json.loads(raw)
            answer["goal"] = int(fields["goal"][0]["编号"])
            if len(shown) == 1:
                answer["leisure"] = answer["goal"]
            return policy.encode(answer)

        log = run_day(world, send)
        self.assertEqual(len(shown), 2)
        self.assertEqual(shown[0], shown[1])
        row = log["210801/1/0/work"]
        self.assertEqual(row["answerNumber"], 2)
        self.assertEqual(len(row["menu41"]["wire"]), 2)
        first = json.loads(row["menu41"]["wire"][0]["raw"])
        self.assertEqual(first["leisure"], first["goal"])
        accepted = json.loads(row["attempts"][0]["raw"])
        self.assertEqual(accepted["goal"], shown[1]["goal"][0]["选项"])
        self.assertEqual(accepted["leisure"], shown[1]["leisure"][0]["活动"])
        groups = defaultdict(Counter)
        report44.count_window(row, groups)
        self.assertEqual(groups["work"]["一次通过"], 0)
        self.assertEqual(groups["work"]["重答次数"], 1)
        self.assertEqual(groups["work/leisure"]["末答用有效编号"], 1)

    def test_daily_identifiers_are_local_and_do_not_authorize_other_fields(self):
        fields = {"hours": ["半天", "全天"], "housing": ["购房"], "leisure": []}
        books = choice44.codebooks("window", fields, reserved={"12", "35"})
        self.assertEqual(books, choice44.codebooks("window", fields, reserved={"12", "35"}))
        self.assertNotEqual(books, choice44.codebooks("other", fields))
        codes = [code for book in books.values() for code in book]
        self.assertEqual(len(set(codes) | {"12", "35"}), 5)
        code = next(iter(books["hours"]))
        for wrong in (int(code), True, 1.5, "99x"):
            answer = choice44.translate({"housing": wrong}, books)
            with self.assertRaises(ValueError):
                society.validate_fields(answer, fields)
        self.assertEqual(choice44.translate({"hours": int(code)}, books), {"hours": "半天"})
        duplicate = '{"hours":11,"hours":12}'
        self.assertEqual(choice44.daily_reply(duplicate, books), duplicate)
        with self.assertRaises(ValueError):
            confirm33.decide('{"decision":1}')

    def test_invitation_keys_and_choices_are_distinct(self):
        obs = {"日": 2, "本人": "甲#0", "编号选择44": True}
        page = [{"编号": 4}, {"编号": 12}]
        number = next(k for k, v in reply39.reply_codes(obs, page).items() if v == "接受")
        for attempt in (1, 2, 8):
            self.assertIn(number + " 接受", reply39.prompt(obs, page, attempt)[1]["content"])
        self.assertEqual(
            reply39.parse(page, policy.encode({"4": int(number)}), obs=obs),
            {4: "接受", 12: "暂缓"},
        )
        for invalid in ('{"4":true}', '{"4":0}', '{"3":1}', '{"4":1,"4":2}'):
            with self.assertRaises(ValueError):
                reply39.parse(page, invalid, obs=obs)

    def test_survey_discretion_and_original_score(self):
        def score(raw, kind="满意度"):
            return probes21.score_reply(raw, kind, numbered=True)

        for raw in ('{"pick":0}', '{"pick":"0"}', '{"satisfaction":0}'):
            self.assertEqual(score(raw), ("有效", 0))
        self.assertEqual(score("{}"), ("跳过", None))
        for raw in ('{"pick":true}', '{"pick":11}', '{"pick":1,"pick":2}', '{"pick":1.5}'):
            self.assertEqual(score(raw), ("无效", None))
        self.assertEqual(score('{"profile":[1,1,1,1,1,1,1,1,1]}', "情境1"), ("有效", [5] * 9))
        self.assertEqual(score('{"接受":false}', "配对0-0")[0], "有效")
        self.assertEqual(score("{}", "入镇"), ("跳过", None))

    def test_separate_trial_directory_and_combined_cap(self):
        base = {"previousSpend": {"earlier": 798}, "combinedLimit": 800}
        trial = launch44.trial_spec(base)
        offline = launch44.trial_spec(base, offline_seed=210801)
        self.assertNotEqual(trial["stage"], offline["stage"])
        with self.assertRaisesRegex(ValueError, "预算"):
            launch44.launch40.budget(trial)
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, "混用"):
                launch44.dispatch({}, trial, Path(temp), simulator=lambda *_: None)
            with self.assertRaisesRegex(ValueError, "混用"):
                launch44.dispatch({}, offline, launch44.TRIAL, simulator=lambda *_: None)

    def test_day_180_survey_retains_open_questions_and_pair_order(self):
        world = fresh()
        world["day"] = 180

        def measure(key, route, messages):
            kind = key.split("/")[-1]
            text = messages[1]["content"]
            if kind == "满意度":
                self.assertNotIn("satisfaction", text)
                self.assertIn("pick", text)
                return '{"pick":6}'
            if kind.startswith(("自评", "情境")):
                return '{"profile":[1,2,3,4,5,1,2,3,4]}'
            if kind.startswith("配对"):
                return '{"接受":false}'
            self.assertIn("回答", text)
            return "{}"

        rows = probes21.collect(world, ["offline"] * 5, SimpleNamespace(map=map), measure)
        for records in rows.values():
            self.assertEqual(Counter(r["status"] for r in records), {"有效": 13, "跳过": 2})
            self.assertEqual(records[0]["value"], 6)
            self.assertEqual({r["kind"][-1] for r in records if r["kind"].startswith("配对")}, set("01234567"))
