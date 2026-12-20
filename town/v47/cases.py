"""Use independent local histories to compare two new renderings with the original."""

import json
import random
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass

from .. import cognition17, engine, launch28, launch44, menu41, offline44, policy
from ..v45 import choice
from . import menu

SEEDS = (470311, 470312)
ORDERS = ("base", "repeat", "workReverse", "leisureReverse", "rotate")


def work_rows(plan):
    def synthetic(key, route, messages):
        return policy.encode(offline44.answer_for(messages[1]["content"]))

    with menu41.menu_rules(), ThreadPoolExecutor(4) as pool:
        for seed in SEEDS:
            world = engine.create(100, seed, launch44.SETTINGS)
            selected = set()
            for day in range(1, 5):
                session = menu41.MenuSession(world, plan, pool, synthetic)
                engine.advance(world, decisions=session)
                if day not in (1, 4):
                    continue
                rows = []
                for key, row in sorted(session.log.items()):
                    if not key.endswith("/work") or int(key.split("/")[2]) in selected:
                        continue
                    if row["menu41"]["codes"] and len(row["mapping"]) >= 4:
                        rows.append(row)
                for row in random.Random(seed * 10 + day).sample(rows, 4):
                    selected.add(int(row["key"].split("/")[2]))
                    yield row


def arrange(original, order):
    if order not in ORDERS:
        raise ValueError("未登记的菜单顺序")
    form = deepcopy(original)
    obs = json.loads(form.messages[1]["content"])
    work = obs["选项"]
    leisure = obs["可选顶层字段及合法值"]["leisure"]
    if order == "workReverse":
        work.reverse()
    elif order == "leisureReverse":
        leisure.reverse()
    elif order == "rotate":
        work.append(work.pop(0))
        leisure.append(leisure.pop(0))
    choice.encode_observation(form.messages, obs)
    return form


@dataclass
class Task:
    key: str
    model: str
    view: cognition17.Presentation
    form: choice.Question
    work: list
    leisure: list

    @property
    def messages(self):
        return self.form.messages

    def evaluate(self, raw):
        seed, day, actor, _, variant, order, _ = self.key.split("/")
        case = dict(resident=f"{seed}/{day}/{actor}", variant=variant, order=order)
        obs = json.loads(self.view.messages[1]["content"])
        translated = menu.primary_reply(raw, self.form, False)
        try:
            draft = launch28.normalize(
                self.view, translated, self.view.mapping.values(),
                obs["可选顶层字段及合法值"], typed_codes=True,
            )
        except ValueError:
            return dict(case, valid=False)
        answer = json.loads(self.view.decode(draft))
        pick = answer["pick"]
        leisure = answer.get("leisure")
        return dict(
            case, valid=True, pick=pick, leisure=leisure,
            workRank=self.work.index(pick) + 1, workCount=len(self.work),
            leisureRank=self.leisure.index(leisure) + 1 if leisure else None,
            leisureCount=len(self.leisure),
        )


def menu_order(form, view):
    obs = json.loads(form.messages[1]["content"])
    work = []
    leisure = []
    named = isinstance(form, menu.NamedQuestion)
    for item in obs["选项"]:
        code = form.actions[item["pick"]] if named else item["pick"]
        work.append(view.mapping[code])
    for item in obs["可选顶层字段及合法值"]["leisure"]:
        code = form.activities[item["leisure"]] if named else item["leisure"]
        leisure.append(form.leisure[code])
    if sorted(work) != sorted(view.mapping.values()) or sorted(leisure) != sorted(form.leisure.values()):
        raise ValueError("题目中存在遗漏或重复选择")
    return work, leisure


def generate(plan):
    tasks = []
    for row in work_rows(plan):
        view = cognition17.Presentation(row["messages"], row["mapping"], row["budget"])
        for variant in menu.VARIANTS:
            original = menu.question(row["key"], view.messages, variant=variant)
            for order in ORDERS:
                form = arrange(original, order)
                work, leisure = menu_order(form, view)
                for route in plan["models"]:
                    key = "/".join((row["key"], variant, order, route["label"].split()[0]))
                    tasks.append(Task(key, route["model"], view, form, work, leisure))
    if len(tasks) != 1200 or len({q.key for q in tasks}) != len(tasks):
        raise ValueError("任务数量不符")
    random.Random(470313).shuffle(tasks)
    return tasks
