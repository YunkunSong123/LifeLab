"""Render paired scenarios with the study's own menu, settlement and retry code."""

import json
import random
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, nullcontext
from dataclasses import dataclass
from types import SimpleNamespace
from unittest.mock import patch

from .. import (
    batch21,
    cognition17,
    engine,
    launch28,
    launch44,
    menu41,
    policy,
    reply39,
    server,
)
from ..v45 import choice, layout, offline
from ..v47 import cases
from ..v48 import session, study
from ..v48c import recovery
from ..v48d import single_invitation_retries
from ..v49 import protocol

SEED = 490314
SAMPLE = 16
MISSES = [(6, 30), (7, 30), (22, 67), (32, 33), (32, 89), (38, 43)]


class WorkDone(Exception):
    pass


def work_rows(plan, revised, tired):
    world = engine.create(100, SEED, launch44.SETTINGS)
    original = batch21.BatchController.work

    def collect(controller, w, ready, reserved):
        if tired:
            for person in ready:
                person["energy"] = 40
        original(controller, w, ready, reserved)
        raise WorkDone

    def simulated(key, model, messages):
        if "/work/" in key:
            return policy.encode(offline.inline_answer(json.loads(messages[1]["content"])))
        raise ValueError("只模拟工作菜单")

    with (
        protocol.careers() if revised else nullcontext(),
        patch.object(batch21.BatchController, "work", collect),
        ThreadPoolExecutor(4) as pool,
    ):
        current = menu41.MenuSession(world, plan, pool, simulated)
        try:
            engine.advance(world, decisions=current)
        except WorkDone:
            return current.log
    raise ValueError("没有工作窗口")


@dataclass
class Work(cases.Task):
    def evaluate(self, raw):
        result = super().evaluate(raw)
        result.update(slot="work", orderShown=self.work, leisureShown=self.leisure)
        return result


def work_items(plan):
    logs = {
        (variant, tired): work_rows(plan, variant == "new", tired)
        for variant in ("old", "new")
        for tired in (False, True)
    }
    eligible = []
    for key, row in sorted(logs["old", False].items()):
        shown = row["menu41"]["position48"]
        if not shown.get("leisure") or not all(
            shown["work"][i][0].startswith("job") for i in (0, -1)
        ):
            continue
        if any(rows[key]["menu41"]["position48"] != shown for rows in logs.values()):
            raise ValueError("不同条件菜单或编号不一致")
        eligible.append(key)
    for key in random.Random(SEED).sample(eligible, SAMPLE):
        for (variant, tired), rows in logs.items():
            row = rows[key]
            view = cognition17.Presentation(row["messages"], row["mapping"], row["budget"])
            obs = json.loads(view.messages[1]["content"])
            if (obs["精力"] == 40) != tired or ("工作体验" in obs) != (variant == "new"):
                raise ValueError("精力或职业处理不符")
            order = {
                kind: [item for item, code in entries]
                for kind, entries in row["menu41"]["position48"].items()
            }
            form = layout.question(key, view.messages)
            sheet = json.loads(form.messages[1]["content"])
            shown = session.arrange(sheet, view.mapping, form.leisure, order)
            if shown != row["menu41"]["position48"]:
                raise ValueError("题面排列和日志不符")
            choice.encode_observation(form.messages, sheet)
            for condition in ("tired",) if tired else ("base", "repeat", "workReverse"):
                test = form if tired else cases.arrange(form, condition)
                work, leisure = cases.menu_order(test, view)
                for route in plan["models"]:
                    task = f"{key}/{variant}/{condition}/{route['label'].split()[0]}"
                    yield Work(task, route["model"], view, test, work, leisure)


def day38(db, plan):
    # The stopped day has receipts but no decisions row. Reconstruct only in memory.
    w = server.unpack(db.execute("SELECT model FROM frames WHERE id=1 AND day=37").fetchone()[0])

    def forbidden(*args):
        raise ValueError("没有原回执，禁止发起请求")

    meter = launch28.ReliableMeter(SimpleNamespace(db=db), plan, 800, forbidden, offline=True)

    def existing(key, model, messages):
        # A plain function also leaves the original positions table read-only.
        return meter(key, model, messages)

    with ThreadPoolExecutor(4) as pool:
        current = menu41.MenuSession(w, plan, pool, existing)
        engine.advance(w, decisions=current)
        return current.log


@dataclass
class Reply:
    key: str
    model: str
    messages: list
    obs: dict
    page: list

    def evaluate(self, raw):
        day, actor, variant, order, _ = self.key.split("/")
        result = {"slot": "reply", "resident": f"{day}/{actor}", "variant": variant, "order": order}
        try:
            answer = reply39.parse(self.page, raw, obs=self.obs)
        except ValueError:
            return dict(result, valid=False)
        return dict(result, valid=True, pick=answer[self.page[0]["编号"]])


def reply_items(plan):
    uri = (recovery.FOLDER / "study.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, check_same_thread=False)) as db:
        db.execute("BEGIN")
        for day, actor in MISSES:
            if day == 38:
                rows = day38(db, plan)
            else:
                rows = server.unpack(
                    db.execute("SELECT log FROM decisions WHERE id=1 AND day=?", (day,)).fetchone()[
                        0
                    ]
                )
            row = rows[f"210801/{day}/{actor}/social"]
            obs = json.loads(row["messages"][1]["content"])
            [(_, page)] = list(reply39.pages(obs))
            tries = [part for part in row["phases31"] if part["phase"] == "reply"]
            if len(page) != 1 or len(tries) != 8 or not all("error" in part for part in tries):
                raise ValueError("单人邀约不是原始失败题")
            for trial in range(4):
                variant = "new" if trial else "old"
                with single_invitation_retries() if trial else nullcontext():
                    messages = reply39.prompt(obs, page, 2)
                messages[0]["content"] += "上次选择未生效。" + tries[0]["error"]
                if not trial and policy.fingerprint(messages) != tries[1]["prompt"]:
                    raise ValueError("重答对照与原题指纹不符")
                for route in plan["models"]:
                    key = f"{day}/{actor}/{variant}/{trial}/{route['label'].split()[0]}"
                    yield Reply(key, route["model"], messages, obs, page)


def generate(plan):
    with recovery.version(), study.runtime():
        tasks = [*work_items(plan), *reply_items(plan)]
    count = len(plan["models"]) * (SAMPLE * 8 + len(MISSES) * 4)
    if len(tasks) != count or len({t.key for t in tasks}) != count:
        raise ValueError("诊断题数或键不符")
    random.Random(SEED + 1).shuffle(tasks)
    return tasks
