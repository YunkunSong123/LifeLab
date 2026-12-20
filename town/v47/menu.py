"""Use unambiguous action names as local answer keys; keep settlement codes private."""

import json
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
from unittest.mock import patch

from .. import choice31, engine, policy
from ..v45 import choice, layout

VARIANTS = ("codes", "names", "compare")
COMPARE = (
    "看完全部选项，先根据自己的处境和意愿，分别比较各主行动和各休闲活动。"
    "想象把菜单倒过来，仍选自己更愿意做的那项。无需说明理由。"
)


@dataclass
class NamedQuestion(choice.Question):
    actions: dict
    activities: dict


def action_name(title):
    name = title.split("，", 1)[0].split(" ", 1)[0]
    if name not in engine.JOBS and name not in (
        "求职", "本次不参与", "尝试购设备并招聘", "尝试购设备自营", "用现有设备尝试招聘",
    ):
        raise ValueError("未登记的工作选项 " + name)
    return name


def question(key, original, attempt=1, *, variant):
    if variant not in VARIANTS:
        raise ValueError("未知题型")
    form = layout.question(key, original, attempt)
    if not key.endswith("/work") or variant == "codes":
        return form
    messages = form.messages
    obs = json.loads(messages[1]["content"])
    actions = {}
    activities = {}
    for item in obs["选项"]:
        name = action_name(item["行动"])
        if name in actions:
            raise ValueError("工作名称不唯一，不能推断选项")
        actions[name] = item["pick"]
        item["pick"] = name
    for item in obs["可选顶层字段及合法值"].get("leisure", []):
        name = item.pop("活动")
        code = item["leisure"]
        if name in activities or form.leisure[code] != name:
            raise ValueError("休闲名称与选项不符")
        activities[name] = code
        item["leisure"] = name
    system = messages[0]["content"]
    system = system.replace("主行动编号", "主行动名称").replace("休闲编号", "休闲名称")
    system = system.replace("把占位文字换成所选的一个编号字符串。", "原样填写所选行的名称。")
    system = system.replace("或多个编号", "或多个选项").replace(
        "不指定也有编号", "不想指定可选“不指定”"
    )
    messages[0]["content"] = system
    if variant == "compare":
        obs["请作答"] = COMPARE + obs["请作答"]
    choice.encode_observation(messages, obs)
    return NamedQuestion(messages, form.leisure, form.fields, form.services, actions, activities)


def primary_reply(raw, form, market):
    if not isinstance(form, NamedQuestion):
        return layout.primary_reply(raw, form, market)
    if not policy.valid_size(raw, None):
        return raw
    try:
        answer = choice31.parse(raw)
    except ValueError:
        return raw
    name = answer.get("pick")
    if not isinstance(name, str) or name not in form.actions:
        return "{}"
    answer["pick"] = form.actions[name]
    if "leisure" in answer and answer["leisure"] not in ("", None):
        activity = answer["leisure"]
        if not isinstance(activity, str) or activity not in form.activities:
            return "{}"
        answer["leisure"] = form.activities[activity]
    return layout.primary_reply(policy.encode(answer), form, market)


@contextmanager
def protocol(variant):
    with (
        patch.object(choice, "question", partial(question, variant=variant)),
        patch.object(choice, "primary_reply", primary_reply),
    ):
        yield
