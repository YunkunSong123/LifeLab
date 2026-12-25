"""Offline checks for authorization of work and market decisions."""

import json
import unittest
from copy import deepcopy
from itertools import product

from town import cognition17, confirm33, format22, policy, society


def presentation(slot):
    menu = {"pass": "本次不参与"}
    obs = {"日": 18, "本人": "林青#7", "现金": 250, "余餐": 5}
    if slot == "work":
        menu.update(
            seek="求职，比较净报酬，未获合适岗位可自营",
            job0="店员 8小时 零售每份5币",
            crew="尝试购设备并招聘，允许分期，先付工资，未招到人仍可能自营",
        )
        allowed = {k: society.EXTRA[k] for k in ("housing", "pool", "goal")}
        obs.update(住房价=150, 设备价=100)
    else:
        menu.update({"0": "不补食材，可选一项服务", "1": "买1份食材，共8币，每份3餐"})
        allowed = {
            "aid": ("亲友赠餐", "公共售餐"),
            "extra": ("技能课",),
            "shift": society.EXTRA["shift"],
        }
        obs.update(食材单价=8)
    mapping = cognition17.aliases("confirm33/" + slot, menu)
    obs["选项"] = [{"编号": code, "行动": menu[key]} for code, key in mapping.items()]
    obs["附加选项"] = allowed
    messages = [
        {"role": "system", "content": ""},
        {"role": "user", "content": policy.encode(obs)},
    ]
    view = cognition17.Presentation(messages, mapping, 256)
    return format22.clarify(view, slot)


def draft_for(view, pick, **fields):
    code = next(code for code, key in view.mapping.items() if key == pick)
    return policy.encode({"pick": code, **fields})


class ConfirmationChecks(unittest.TestCase):
    def check_decisions(self, slot, draft, decisions, expected):
        view = presentation(slot)
        raw = draft_for(view, **draft)
        sent = {}

        def send(field, number, messages):
            self.assertEqual(number, 1)
            self.assertNotIn(field, sent)
            sent[field] = messages
            return policy.encode({"decision": decisions[field]})

        final, record = confirm33.authorize(view, slot, raw, send)
        self.assertEqual(list(sent), list(decisions))
        self.assertEqual(json.loads(view.decode(final)), expected)
        self.assertEqual(final, draft_for(view, **expected))
        self.assertEqual(
            confirm33.replay(view, slot, raw, record), (final, list(sent.values()))
        )
        if not decisions:
            self.assertIsNone(record)
            return {}
        self.assertEqual(record["draft"], raw)
        self.assertEqual([c["field"] for c in record["checks"]], list(decisions))
        proposals = {}
        for check in record["checks"]:
            field = check["field"]
            self.assertEqual(check["decision"], decisions[field])
            text = sent[field][1]["content"].splitlines()[0]
            proposals[field] = json.loads(text)["待核对草稿"]
            self.assertEqual(proposals[field], check["terms"])
        return proposals

    def test_crew_with_purchase_and_pool_in_settlement_order(self):
        draft = {"pick": "crew", "housing": "购房", "pool": "合作", "goal": "提高技能"}
        for housing, crew in product(confirm33.CHOICES, repeat=2):
            for pool in confirm33.CHOICES if crew == "确认" else (None,):
                with self.subTest(housing=housing, crew=crew, pool=pool):
                    decisions = {"housing": housing, "crew": crew}
                    expected = {
                        "pick": "crew" if crew == "确认" else "pass",
                        "goal": "提高技能",
                    }
                    if housing == "确认":
                        expected["housing"] = "购房"
                    if pool:
                        decisions["pool"] = pool
                    if pool == "确认":
                        expected["pool"] = "合作"
                    proposals = self.check_decisions("work", draft, decisions, expected)
                    self.assertIn("150币", proposals["housing"]["实际后果"])
                    equipment = proposals["crew"]
                    self.assertIn("100币", equipment["实际后果"])
                    self.assertIn("50币", equipment["实际后果"])
                    self.assertIn("招聘", equipment["原主选项"])
                    if housing == "确认":
                        self.assertEqual(equipment["此前已确认的购房支出"], 150)
                        self.assertEqual(equipment["购房后可用现金"], 100)
                    else:
                        self.assertNotIn("此前已确认的购房支出", equipment)
                        self.assertNotIn("购房后可用现金", equipment)

    def test_job_and_optional_choices_remain_independent(self):
        draft = {"pick": "job0", "housing": "购房", "pool": "合作"}
        for housing, pool in product(confirm33.CHOICES, repeat=2):
            with self.subTest(housing=housing, pool=pool):
                expected = {"pick": "job0"}
                if housing == "确认":
                    expected["housing"] = "购房"
                if pool == "确认":
                    expected["pool"] = "合作"
                proposals = self.check_decisions(
                    "work", draft, {"housing": housing, "pool": pool}, expected
                )
                self.assertIn("店员", proposals["pool"]["原主选项"])
                self.assertIn("平分", proposals["pool"]["实际后果"])

    def test_market_aid_never_changes_order_or_extra_service(self):
        for mode, choice in product(("亲友赠餐", "公共售餐"), confirm33.CHOICES):
            with self.subTest(mode=mode, choice=choice):
                order = {"pick": "1", "extra": "技能课", "shift": "白班"}
                draft = dict(order, aid=mode)
                proposals = self.check_decisions(
                    "market",
                    draft,
                    {"aid": choice},
                    draft if choice == "确认" else order,
                )
                aid = proposals["aid"]
                self.assertEqual(aid["行动"], mode)
                self.assertIn("买1份食材", aid["原主选项"])
                expected = "免费赠给" if mode == "亲友赠餐" else "每餐付3币"
                self.assertIn(expected, aid["实际后果"])

    def test_no_confirmation_for_ordinary_actions(self):
        for slot, draft in (
            ("work", {"pick": "job0", "pool": "独立", "housing": "暂缓"}),
            ("work", {"pick": "seek"}),
            ("work", {"pick": "pass"}),
            ("market", {"pick": "0", "extra": "技能课"}),
            ("market", {"pick": "1", "shift": "夜班"}),
        ):
            with self.subTest(slot=slot, draft=draft):
                self.check_decisions(slot, draft, {}, draft)

    def test_only_an_explicit_single_decision_authorizes(self):
        view = presentation("work")
        draft = draft_for(view, "crew")
        for raw in (
            None,
            "确认",
            '{"decision":"撤回","decision":"确认"}',
            '{"decision":"确认","pick":"123"}',
            '{"decision":"同意"}',
            '{"decision":true}',
            '{"decision":["确认"]}',
            '{"decision":null}',
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                confirm33.authorize(
                    view, "work", draft, lambda *_, raw=raw: raw, attempts=1
                )

    def test_bad_drafts_do_not_reach_confirmation(self):
        view = presentation("market")
        valid = draft_for(view, "1", aid="亲友赠餐")
        duplicate = valid[:-1] + ',"aid":"公共售餐"}'
        for draft in (
            duplicate,
            draft_for(view, "1", aid="直接送餐"),
            draft_for(view, "pass", aid="公共售餐"),
            policy.encode({"pick": "1", "aid": "亲友赠餐"}),
        ):
            with self.subTest(draft=draft), self.assertRaises(ValueError):
                confirm33.authorize(
                    view,
                    "market",
                    draft,
                    lambda *_: self.fail("无效草稿不应发出确认请求"),
                )

    def test_retry_and_replay_are_bound_to_the_original_proposal(self):
        view = presentation("market")
        draft = draft_for(view, "1", aid="公共售餐")
        replies = ['{"decision":"撤回","decision":"确认"}', '{"decision":"确认"}']

        def send(field, number, messages):
            self.assertEqual(field, "aid")
            return replies[number - 1]

        final, record = confirm33.authorize(view, "market", draft, send)
        self.assertEqual(final, draft)
        replayed, prompts = confirm33.replay(view, "market", draft, record)
        self.assertEqual(replayed, draft)
        self.assertEqual(len(prompts), 2)
        self.assertEqual(prompts[0][1], prompts[1][1])
        self.assertNotEqual(prompts[0][0], prompts[1][0])
        attempts = record["checks"][0]["attempts"]
        self.assertEqual([x["raw"] for x in attempts], replies)
        for change in ("field", "terms", "decision", "raw", "prompt", "missing"):
            altered = deepcopy(record)
            check = altered["checks"][0]
            if change == "field":
                check["field"] = "pool"
            elif change == "terms":
                check["terms"]["行动"] = "亲友赠餐"
            elif change == "decision":
                check["decision"] = "撤回"
            elif change == "raw":
                check["attempts"][1]["raw"] = '{"decision":"撤回"}'
            elif change == "prompt":
                check["attempts"][0]["prompt"] = "伪造"
            else:
                check["attempts"].pop()
            with self.subTest(change=change), self.assertRaises(ValueError):
                confirm33.replay(view, "market", draft, altered)
        other = draft_for(view, "1", aid="亲友赠餐")
        with self.assertRaises(ValueError):
            confirm33.replay(view, "market", other, record)
