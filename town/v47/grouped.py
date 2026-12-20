"""Exploratory recheck. Place each choice field next to its own options."""

import json
from contextlib import contextmanager
from copy import deepcopy
from functools import partial
from unittest.mock import patch

from ..v45 import choice
from . import cases, menu

VARIANT = "grouped"
CODE_CUE = "codeCompare"


def group(form):
    if not isinstance(form, menu.NamedQuestion):
        return form
    messages = form.messages
    obs = json.loads(messages[1]["content"])
    prompt = obs.pop("请作答")
    actions = obs.pop("选项")
    leisure = obs["可选顶层字段及合法值"].pop("leisure", [])
    obs["pick 主行动单选"] = actions
    system = messages[0]["content"].replace(
        "pick必填，从最后的主行动选项中只选一项。", "pick只填主行动栏中某行的pick值。"
    )
    if leisure:
        obs["leisure 休闲单选"] = leisure
        obs["个人休闲"] = obs["个人休闲"].replace(
            "休闲菜单见“可选顶层字段及合法值”中的leisure。", "休闲菜单见末尾的leisure栏。"
        ).replace("也可选“不指定”", "可以不指定活动")
        system = system.replace(
            "leisure单独从休闲菜单选一项。不想指定可选“不指定”，放弃主行动仍可选休闲。",
            "leisure只填休闲栏中某行的leisure值。两栏的名称不能混用，任一栏均可独立放弃。",
        )
    obs["请作答"] = prompt
    messages[0]["content"] = system
    choice.encode_observation(messages, obs)
    return form


def cue(form):
    obs = json.loads(form.messages[1]["content"])
    obs["请作答"] = menu.COMPARE + obs["请作答"]
    choice.encode_observation(form.messages, obs)
    return form


def question(key, original, attempt=1, *, variant):
    if variant == CODE_CUE:
        form = menu.question(key, original, attempt, variant="codes")
        return cue(form) if key.endswith("/work") else form
    if variant != VARIANT:
        raise ValueError("未登记题型")
    return group(menu.question(key, original, attempt, variant="names"))


@contextmanager
def protocol(variant):
    with (
        patch.object(choice, "question", partial(question, variant=variant)),
        patch.object(choice, "primary_reply", menu.primary_reply),
    ):
        yield


def tasks(original):
    results = []
    for key, route, task, _ in original:
        if "/names/" in key:
            key = key.replace("/names/", "/" + VARIANT + "/")
            form = group(deepcopy(task.form))
        elif "/codes/" in key:
            key = key.replace("/codes/", "/" + CODE_CUE + "/")
            form = cue(deepcopy(task.form))
        else:
            continue
        results.append(cases.Task(
            key, task.model, task.view, form, task.work, task.leisure
        ))
    return results
