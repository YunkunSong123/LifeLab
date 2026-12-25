"""Keep first answers, quantities, and the budget intact when repairing late market retries."""

import json
import unittest

from test_choice45 import market
from town import policy
from town.v45 import layout
from town.v48b import __main__ as prior
from town.v48c import market as reminder
from town.v48c import recovery


class MarketRetry(unittest.TestCase):
    def test_reminder_never_adds_a_quantity_and_cannot_authorize_a_purchase(self):
        view = market()
        key = "210801/3/5/market"
        for stock in (True, False):
            if not stock:
                obs = json.loads(view.messages[1]["content"])
                obs["选项"] = [row for row in obs["选项"] if row["编号"] != "111"]
                view.messages[1]["content"] = policy.encode(obs)
                del view.mapping["111"]
            first = layout.question(key, view.messages)
            self.assertEqual(reminder.question(key, view.messages), first)
            expected = ["pass", "1", "0"] if stock else ["pass", "0"]
            for attempt in (2, 3, 8):
                form = reminder.question(key, view.messages, attempt)
                self.assertEqual(form.aliases, first.aliases)
                self.assertEqual(form.services, first.services)
                self.assertEqual(form.fields, first.fields)
                prompt = json.loads(form.messages[1]["content"])["请作答"]
                self.assertEqual(prompt["pick全部可选值"], expected)
                if attempt >= 3:
                    self.assertEqual([item["pick"] for item in prompt["逐项核对"]], expected)
                for value in expected:
                    raw = layout.primary_reply(policy.encode({"pick": value}), form, True)
                    self.assertEqual(json.loads(view.decode(raw))["pick"], value)
                for raw in ('{"pick":"2"}', '{"pick":2}', '{"pick":"0","extra":"演出"}'):
                    with self.assertRaises(ValueError):
                        view.decode(layout.primary_reply(raw, form, True))

    def test_reused_receipts_are_counted_only_in_the_trial_journal(self):
        spec = {"previousSpend": {prior.STOPPED.name: 0.117416088}}
        initial = prior.allowance(spec)
        spec["previousSpend"][recovery.EXCLUDED] = 0.0189486
        self.assertAlmostEqual(recovery.allowance(spec) - 0.876031632, initial - 0.894980232)
        self.assertEqual(len(recovery.REPLACED), 7)
        self.assertNotIn("210801/3/5/market/1", recovery.REPLACED)
