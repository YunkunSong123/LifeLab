"""Regression cases for two independent purchase decisions and the order controls."""

import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from test_choice44 import PLAN, daily_answer, fresh, run_day
from town import cognition17, launch28, menu41, policy
from town.v45 import choice, layout, probe


def market():
    def item(code, title, cash):
        return {
            "编号": code, "行动": title,
            "预览": {"全额支付后": cash, "加购后余额": {"外卖": cash - 5, "演出": cash - 6},
                     "如足量到手共可供餐": 3 if code == "111" else 0},
        }

    obs = {
        "编号选择44": True, "今晚用餐": {"今天已吃": 0, "家中可吃餐数": 0},
        "服务效果": {"演出": "心情提升", "外卖": "加工已有餐食"},
        "服务价格": {"演出": 6, "外卖": 5}, "服务余量": {"演出": 2, "外卖": 1},
        "选项": [
            {"编号": "821", "行动": "本次不参与"},
            item("111", "买1份食材", 91), item("395", "不补食材，可选一项服务", 100),
        ],
        "可选顶层字段及合法值": {"extra": ["演出", "外卖"], "shift": ["白班", "夜班"]},
        "外卖须补食材": True,
    }
    messages = [{"role": "system", "content": ""}, {"role": "user", "content": policy.encode(obs)}]
    return cognition17.Presentation(messages, {"111": "1", "395": "0", "821": "pass"}, 256)


class SplitChoices(unittest.TestCase):
    def ask(self, send):
        session = choice.SplitSession(fresh(), PLAN, None, send)
        view = market()
        fields = json.loads(view.messages[1]["content"])["可选顶层字段及合法值"]
        session.context.key = "210801/1/0/market"
        session.context.validation = view, view.mapping.values(), fields
        raw = session.request(session.routes[0], deepcopy(view.messages), view.budget)
        return json.loads(view.decode(raw)), session.context.validation_result["menu41"]

    def test_pass_never_opens_a_service_and_food_cannot_authorize_one(self):
        def send(key, route, messages):
            self.assertNotIn("/service/", key)
            self.assertNotIn("extra", messages[0]["content"] + messages[1]["content"])
            if key.endswith("/1"):
                return '{"pick":111,"extra":"演出"}'
            return '{"pick":821}'

        answer, trace = self.ask(send)
        self.assertEqual(answer, {"pick": "pass"})
        self.assertEqual(len(trace["wire"]), 2)
        self.assertNotIn("service45", trace)

    def test_zero_meals_does_not_force_purchase_or_allow_takeout(self):
        def send(key, route, messages):
            if "/service/" not in key:
                return '{"pick":395}'
            options = json.loads(messages[1]["content"])["服务选项"]
            codes = {item["服务"]: item["编号"] for item in options}
            self.assertEqual(set(codes), {"演出", choice.DECLINE})
            return policy.encode({"extra": codes["演出"]})

        self.assertEqual(self.ask(send)[0], {"pick": "0", "extra": "演出"})

    def test_service_retry_cannot_overwrite_or_repeat_the_food_answer(self):
        seen = []

        def send(key, route, messages):
            if "/service/" not in key:
                return '{"pick":111}'
            obs = json.loads(messages[1]["content"])
            seen.append(obs)
            menu = {item["服务"]: item["编号"] for item in obs["服务选项"]}
            self.assertIn("外卖", menu)
            valid = {"extra": int(menu[choice.DECLINE])}
            if len(seen) == 1:
                return policy.encode({**valid, "pick": 395})
            return policy.encode(valid)

        answer, trace = self.ask(send)
        self.assertEqual(answer, {"pick": "1"})
        self.assertEqual(len(trace["wire"]), 1)
        self.assertEqual(len(trace["service45"]["wire"]), 2)
        self.assertEqual(seen[0], seen[1])
        self.assertEqual(trace["service45"]["choice"], choice.DECLINE)

    def test_service_requires_one_valid_code_and_never_guesses(self):
        for raw in ('{"extra":null}', '{"extra":[21]}', '{"extra":true}', '{"extra":"演出"}',
                    '{"extra":21,"extra":21}', '{"extra":99}', '{}', None):
            with self.assertRaises(ValueError):
                choice.service_reply(raw, {"21": "演出"})

        def send(key, route, messages):
            return "{}" if "/service/" in key else '{"pick":111}'

        with self.assertRaisesRegex(ValueError, "服务回答连续无效"):
            self.ask(send)

    def test_work_lists_are_distinct_and_wrong_column_retries(self):
        def send(key, route, messages):
            if "/social/" in key:
                return '{"action":"本次不参与"}'
            obs = json.loads(messages[1]["content"])
            answer = daily_answer(obs, "本次不参与")
            if "/work/" in key:
                codes = [item["编号"] for item in obs["选项"]]
                leisure = [item["编号"] for item in obs["可选顶层字段及合法值"]["leisure"]]
                self.assertIn("pick 主行动单选 " + "、".join(codes), obs["请作答"])
                self.assertIn("leisure 休闲单选 " + "、".join(leisure), obs["请作答"])
                if key.endswith("/0/work/1"):
                    return policy.encode({"pick": leisure[0]})
            return answer

        with patch.object(menu41, "MenuSession", choice.SplitSession):
            log = run_day(fresh(), send)
        self.assertEqual(log["210801/1/0/work"]["answerNumber"], 2)

    def test_pair_moves_options_without_changing_identity_or_draft(self):
        view = market()
        row = vars(view)
        before = deepcopy(row)
        a = probe.rearrange(row, "0")
        b = probe.rearrange(row, "1")
        c = probe.rearrange(row, "0", swap_codes=True)
        self.assertEqual(row, before)
        self.assertEqual(a.mapping, b.mapping)
        self.assertNotEqual(a.mapping, c.mapping)
        left, right, recoded = [json.loads(x.messages[1]["content"]) for x in (a, b, c)]
        right["选项"][:2] = reversed(right["选项"][:2])
        self.assertEqual(left, right)
        for obs, current in [(left, a), (recoded, c)]:
            self.assertEqual([current.mapping[i["编号"]] for i in obs["选项"]], ["0", "1", "pass"])
        form = choice.question("210801/3/0/market", a.messages)
        raw = choice.primary_reply('{"pick":[111,395]}', form, True)
        with self.assertRaises(ValueError):
            launch28.normalize(a, raw, a.mapping.values(), {}, typed_codes=True)

    def test_literal_quantities_are_exact_even_when_codes_are_swapped(self):
        for swap in (False, True):
            view = probe.rearrange(vars(market()), "1", swap_codes=swap)
            form = layout.question("210801/1/0/market", view.messages)
            self.assertEqual({v: k for k, v in form.aliases.items()}, view.mapping)
            for value in (0, "0", 1, "1", "pass"):
                raw = layout.primary_reply(policy.encode({"pick": value}), form, True)
                self.assertEqual(json.loads(view.decode(raw)), {"pick": str(value)})
            for value in (True, 1.0, "01", 2, 111, [1], None):
                raw = layout.primary_reply(policy.encode({"pick": value}), form, True)
                with self.assertRaises(ValueError):
                    view.decode(raw)

    def test_inline_no_order_and_no_extra_are_explicit(self):
        def send(key, route, messages):
            if "/service/" not in key:
                return '{"pick":0}'
            options = json.loads(messages[1]["content"])["服务选项"]
            code = next(item["编号"] for item in options if item["服务"] == choice.DECLINE)
            return policy.encode({"extra": code})

        with layout.protocol():
            answer, trace = self.ask(send)
        self.assertEqual(answer, {"pick": "0"})
        self.assertEqual(trace["service45"]["choice"], choice.DECLINE)
