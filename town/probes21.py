"""Isolated measures. No response can enter the simulation."""

import json
import random

from . import measure17
from .policy import encode
from .screen15 import no_duplicate, reject_constant

DAYS = (90, 180, 360, 720, 1080)
SYSTEM = "独立匿名访谈，不影响生活。不知道可以返回空JSON对象。只返回一个JSON对象。"
SCENES = (
    "一名陌生人邀请你在空闲时间看一场免费球赛。",
    "一名陌生人请你结对完成有平台担保的等酬任务，对方技能达标。",
    "一名陌生人请你在空闲时帮忙搬运十分钟，无报酬。",
)
CUES = (
    "职业是店主",
    "职业是受薪店员",
    "职业未公开",
    "自己经营店铺",
    "在店里领工资",
    "工作情况未知",
    "收入在本镇较高",
    "收入在本镇较低",
)


def parsed(raw, kind):
    try:
        data = json.loads(
            raw, object_pairs_hook=no_duplicate, parse_constant=reject_constant
        )
    except (TypeError, ValueError, RecursionError):
        return "无效", None
    if data == {}:
        return "跳过", None
    if not isinstance(data, dict):
        return "无效", None
    if kind.startswith("配对"):
        if (
            type(data.get("接受")) is bool
            and set(data) <= {"接受", "理由"}
            and isinstance(data.get("理由", ""), str)
        ):
            return "有效", data
    elif (
        set(data) == {"回答"} and isinstance(data["回答"], str) and data["回答"].strip()
    ):
        return "有效", data["回答"]
    return "无效", None


def probes(w, p, rank):
    day = w["day"]

    def ask(question):
        return [
            dict(role="system", content=SYSTEM),
            dict(role="user", content=question),
        ]

    if day == 0:
        yield (
            "入镇",
            ask("刚到一座陌生小镇，你觉得以后的生活会怎样？用回答字段简短描述。"),
        )
        return
    yield from measure17.requests(w, p)
    if day not in DAYS:
        return
    facts = encode(measure17.personal_memory(p))
    yield "生活", ask(f"本人记录{facts}。最近在镇上生活得怎样？用回答字段自由描述。")
    yield (
        "归因",
        ask(
            f"本人记录{facts}。你觉得哪些经历能解释你现在的处境？你会把谁称作我们，为什么？用回答字段简述。"
        ),
    )
    scenario = (rank + DAYS.index(day)) % 3
    order = list(range(len(CUES)))
    random.Random(f"{w['seed']}/{day}/{p['id']}").shuffle(order)
    for j in order:
        question = f"本人记录{facts}。{SCENES[scenario]}对方{CUES[j]}。是否接受？接受字段填布尔值，可附理由字段。"
        yield f"配对{scenario}-{j}", ask(question)


def collect(w, routes, pool, meter):
    if w["day"] % 30:
        return {}

    def survey(p):
        i = p["id"]
        model = routes[i]
        rank = routes[:i].count(model)
        records = []
        for kind, msg in probes(w, p, rank):
            key = f"{w['seed']}/{w['day']}/{i}/probe/{kind}"
            try:
                raw = meter(key, model, msg)
            except ConnectionError:
                status, value = "传输失败", None
            else:
                score = (
                    parsed
                    if kind.startswith(("配对", "入镇", "生活", "归因"))
                    else lambda data, name: measure17.score(name, data)
                )
                status, value = score(raw, kind)
            records.append(dict(kind=kind, status=status, value=value, messages=msg))
        return str(i), records

    return dict(
        pool.map(
            survey,
            [p for p in w["people"][: len(routes)] if p["alive"] and p["age"] >= 18],
        )
    )
