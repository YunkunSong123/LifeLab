"""Build counterfactual observations at the market entrance of a fresh, local day."""

import json
import random
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
from unittest.mock import patch

from .. import (
    batch21, cognition17, engine, launch28, launch44, menu41, offline44,
    policy, policy42, society,
)
from ..v45 import choice, layout

SEED = 460221
COUNT = 16
# Visible servings, cash, meals before dinner, satiety. Prices and menus are fixed.
STATES = {
    "empty": (0, 100, 2, 65),
    "stock": (3, 100, 2, 65),
    "tight": (0, 18, 2, 65),
    "stockTight": (3, 18, 2, 65),
    "hungry": (0, 100, 0, 10),
}


@dataclass
class Item:
    actor: int
    slot: str
    state: str
    order: str
    form: choice.Question
    view: cognition17.Presentation

    @property
    def key(self):
        return f"{SEED}/1/{self.actor}/{self.slot}/{self.state}/{self.order}"

    def evaluate(self, raw):
        result = dict(actor=self.actor, slot=self.slot, state=self.state, order=self.order)
        obs = json.loads(self.form.messages[1]["content"])
        if self.slot == "work":
            result["firstWork"] = self.view.mapping[obs["选项"][0]["pick"]]
            row = obs["可选顶层字段及合法值"]["leisure"][0]
            result["firstLeisure"] = self.form.leisure[row["leisure"]]
        else:
            result["firstFood"] = obs["选项"][0]["pick"]
        allowed = json.loads(self.view.messages[1]["content"])["可选顶层字段及合法值"]
        decoded = layout.primary_reply(raw, self.form, self.slot == "market")
        try:
            draft = launch28.normalize(
                self.view, decoded, self.view.mapping.values(), allowed, typed_codes=True
            )
        except ValueError:
            return dict(result, valid=False)
        answer = json.loads(self.view.decode(draft))
        return dict(result, valid=True, pick=answer["pick"], leisure=answer.get("leisure"))


class SnapshotReady(Exception):
    pass


def snapshot(plan):
    world = engine.create(100, SEED, launch44.SETTINGS)
    people = []

    def stop_at_market(controller, w, residents, price):
        if price != 9 or w is not world:
            raise ValueError("晚市价格或世界不符")
        people.extend(p["id"] for p in residents if p.get("ordering"))
        raise SnapshotReady

    def synthetic_answer(key, route, messages):
        return policy.encode(offline44.answer_for(messages[1]["content"]))

    with (
        menu41.menu_rules(), ThreadPoolExecutor(3) as pool,
        patch.object(batch21.BatchController, "orders", stop_at_market),
    ):
        session = menu41.MenuSession(world, plan, pool, synthetic_answer)
        try:
            engine.advance(world, decisions=session)
        except SnapshotReady:
            pass
    eligible = []
    for actor in sorted(people):
        p = world["people"][actor]
        if (not p["stock"] and not p.get("foodCredit42") and p["meals"] == 2
                and sum(policy42.supply_draws(world, p)) == 1
                and f"{SEED}/1/{actor}/work" in session.log):
            eligible.append(actor)
    # Keep service eligibility constant across the empty and full pantry cases.
    world["services"].pop("餐饮", None)
    return world, session, random.Random(SEED).sample(eligible, COUNT)


def market_view(world, session, actor, state):
    pantry, cash, meals, satiety = STATES[state]
    person = deepcopy(world["people"][actor])
    person["start"] += cash - person["cash"]
    person.update(cash=cash, pantry=pantry, meals=meals, satiety=satiety)
    if person["start"] + sum(value for _, value in person["balance"]) != cash:
        raise ValueError("账本与余额不一致")
    views = []

    def collect(w, p, t, slot, menu, **facts):
        choices = {"pass": "本次不参与", **menu}
        views.append(session.present(w, p, t, slot, choices, facts))
        raise SnapshotReady

    with patch.object(session, "ask", collect):
        try:
            society.Controller(session).orders(world, [person], 9)
        except SnapshotReady:
            pass
    view, = views
    if set(view.mapping.values()) != {"0", "1", "2", "pass"}:
        raise ValueError("可购数量发生变化")
    return view


def generate(plan):
    world, session, actors = snapshot(plan)
    items = []
    for index, actor in enumerate(actors):
        key = f"{SEED}/1/{actor}/work"
        row = session.log[key]
        view = cognition17.Presentation(row["messages"], row["mapping"], row["budget"])
        base = layout.question(key, view.messages)
        for order in ("base", "repeat", "workReverse", "leisureReverse"):
            form = deepcopy(base)
            obs = json.loads(form.messages[1]["content"])
            if order == "workReverse":
                obs["选项"].reverse()
            if order == "leisureReverse":
                obs["可选顶层字段及合法值"]["leisure"].reverse()
            choice.encode_observation(form.messages, obs)
            items.append(Item(actor, "work", "work", order, form, view))

        key = f"{SEED}/1/{actor}/market"
        tail = ["2", "pass"] if index % 4 < 2 else ["pass", "2"]
        for state in STATES:
            view = market_view(world, session, actor, state)
            base = layout.question(key, view.messages)
            if {code: value for value, code in base.aliases.items()} != view.mapping:
                raise ValueError("份数未准确映射到原交易")
            for first in ("0", "1"):
                form = deepcopy(base)
                obs = json.loads(form.messages[1]["content"])
                rows = {entry["pick"]: entry for entry in obs["选项"]}
                other = "1" if first == "0" else "0"
                obs["选项"] = [rows[k] for k in (first, other, *tail)]
                choice.encode_observation(form.messages, obs)
                items.append(Item(actor, "market", state, first, form, view))
                if state == "empty" and int(first) == index % 2:
                    items.append(Item(actor, "market", state, "repeat", form, view))
    if len(items) != COUNT * 15 or len({item.key for item in items}) != len(items):
        raise ValueError("重复或缺少对照题")
    return items
