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


def survey_prompt(kind, messages, *, balance43=False, numbered=False):
    """Clarify response keys without examples, leading values, or a new scoring rule."""
    system, question = messages
    if balance43:
        system = dict(
            system,
            content="这是独立匿名访谈，不影响镇上生活。请根据自身经历直接作答，"
            "只返回一个扁平JSON对象，不加代码块或解释。如确不愿作答可返回空对象{}。",
        )
        if kind.startswith("配对"):
            field = "只用键名“接受”填布尔值true或false；如愿附简短理由，仅可用键名“理由”填不超过50字的字符串。"
            text = question["content"].removesuffix("接受字段填布尔值，可附理由字段。")
        elif kind == "满意度":
            field = "只用英文键名“satisfaction”（勿写中文“满意度”），值为0到10的单个整数，不附理由。"
            text = question["content"]
        elif kind.startswith(("自评", "情境")):
            field = "只用英文键名“profile”，值为按题目顺序排列的九个1到5的整数数组，不要重复题面或本人记录。"
            text = question["content"]
        else:
            field = (
                "只用键名“回答”，值必须是一段简短纯中文字符串（建议80至120字以内），"
                "不要把多个小问题拆成嵌套对象或数组，也不要加reason、reasoning等其他字段。"
            )
            text = question["content"]
        if numbered:
            if kind.startswith("配对"):
                field = (
                    "请选择一项。接受填{\"接受\":true}，不接受填{\"接受\":false}。"
                    "可选填“理由”，限一句。"
                )
            elif kind == "满意度":
                text = text.replace("satisfaction填0至10整数", "从0至10选一个整数")
                field = "只用pick填所选分数，0到10均可。"
            elif kind.startswith(("自评", "情境")):
                field = "只用profile填按题目顺序排列的九个1至5的整数，不复制题目。"
            else:
                field = "只用“回答”填一段简短中文，建议60字内。多问合成一段，不嵌套。"
        return [
            system,
            dict(
                question,
                content=text + "\n作答要求：" + field + "不要加其他字段、代码块或额外说明。",
            ),
        ]
    if kind.startswith("配对"):
        field = "只用键名“接受”填写布尔值。如愿附加简短理由，另用键名“理由”填写字符串。"
        text = question["content"].removesuffix("接受字段填布尔值，可附理由字段。")
    elif kind == "满意度":
        field = "只用键名“satisfaction”，值为题目范围内的整数，不附理由。"
        text = question["content"]
    elif kind.startswith(("自评", "情境")):
        field = "只用键名“profile”，值为按题目顺序排列的九个整数构成的数组。"
        text = question["content"]
    else:
        field = "只用键名“回答”，值为简短的文字字符串。"
        text = question["content"]
    return [
        system,
        dict(
            question,
            content=text
            + "\n如作答，"
            + field
            + "不要加其他字段、代码块或额外说明。不愿作答可直接返回空对象{}。",
        ),
    ]


def score_reply(raw, kind, *, numbered=False):
    if kind.startswith(("配对", "入镇", "生活", "归因")):
        return parsed(raw, kind)
    if numbered and kind == "满意度":
        from . import choice31

        try:
            answer = choice31.parse(raw)
        except ValueError:
            return "无效", None
        if set(answer) == {"pick"}:
            score = answer["pick"]
            if type(score) is str and score in {str(i) for i in range(11)}:
                score = int(score)
            raw = encode({"satisfaction": score})
    return measure17.score(kind, raw)


def collect(w, routes, pool, meter):
    if w["day"] % 30:
        return {}

    def survey(p):
        i = p["id"]
        model = routes[i]
        rank = routes[:i].count(model)
        records = []
        for kind, msg in probes(w, p, rank):
            cfg = w.get("cfg", {})
            if cfg.get("balance42") or cfg.get("balance43"):
                msg = survey_prompt(
                    kind, msg, balance43=bool(cfg.get("balance43")),
                    numbered=bool(cfg.get("choice44")),
                )
            key = f"{w['seed']}/{w['day']}/{i}/probe/{kind}"
            try:
                raw = meter(key, model, msg)
            except ConnectionError:
                status, value = "传输失败", None
            else:
                status, value = score_reply(raw, kind, numbered=cfg.get("choice44"))
            records.append(dict(kind=kind, status=status, value=value, messages=msg))
        return str(i), records

    return dict(
        pool.map(
            survey,
            [p for p in w["people"][: len(routes)] if p["alive"] and p["age"] >= 18],
        )
    )
