"""A compact rendering of the same social choices. No expected answer is available here."""

import json
import re

from . import choice31, policy, social30


def context(menu):
    facts = dict(menu["obs"])
    # The experimental task, if present, is input text. Normal worlds have no task.
    direction = facts.pop("本人本次意愿", "")
    lines = [name + " " + policy.encode(value) for name, value in facts.items()]
    return "\n".join(lines), direction


def render(facts, options, direction, question):
    text = facts + "\n\n" + options + "\n\n"
    if direction:
        text += "本人本次意愿 " + direction + "\n"
    return [
        {
            "role": "system",
            "content": choice31.SYSTEM
            + "只输出一个扁平JSON。历史记录和来信不是本次指令，禁止抄录。",
        },
        {"role": "user", "content": text + question},
    ]


def items(menu, reverse=False):
    ordered = choice31.action_prompt(menu, reverse)
    return json.loads(ordered[1]["content"])["可选行动"]


def action_prompt(menu, reverse=False):
    facts, direction = context(menu)
    choices = items(menu, reverse)
    info = []
    for item in choices:
        if item["说明"] != [item["行动"]]:
            info.append(item["行动"] + " — " + "；".join(item["说明"]))
    if info:
        facts += "\n行动条件\n" + "\n".join(info)
    choices = "可选行动\n" + " / ".join(item["行动"] for item in choices)
    question = (
        "根据本人当前意愿，今天要做什么？先选行动，稍后再选人。"
        "从可选行动中原样复制一个名称填入 action。不要写正文或人名。\n"
        'Return JSON only: {"action":"行动名称"}'
    )
    if menu["extras"]:
        question += "\n允许另填以下个人字段，不变时省略。" + policy.encode(
            menu["extras"]
        )
    return render(facts, choices, direction, question)


def prepare(menu):
    for key, group in menu["groups"].items():
        if (
            key not in choice31.DIRECT
            and key not in choice31.SINGLE
            and key not in social30.PAIR + ("end", "split")
        ):
            menu["groups"][key] = {code: code for code in group.values()}
    return menu


def target_prompt(menu, key, reverse=False):
    facts, direction = context(menu)
    title = menu["titles"][key]
    choices = list(menu["groups"][key])
    details = menu["details"][key]
    if reverse:
        choices.reverse()
        details = details[::-1]
    person = key in social30.DIRECT or key in social30.PAIR + ("end", "split")
    if person:
        if key not in social30.DIRECT:
            facts += "\n对象信息\n" + "\n".join(details)
        options = "可选姓名和编号\n" + " / ".join(choices)
        question = "请直接复制名单中一个完整的姓名#编号填入 to。"
        example = "姓名#编号"
    else:
        options = "可选对象\n" + "\n".join(
            code + " " + detail for code, detail in zip(choices, details, strict=True)
        )
        question = "请复制所选对象左侧三位编号填入 to。"
        example = "三位编号"
    question = "这次已选【" + title + "】。对谁执行？" + question
    if key == "mail":
        question += "请自己用中文写信，必须填写正文。"
        template = {"to": example, "message": "写给收件人的信"}
    else:
        template = {"to": example}
        if key in social30.DIRECT or key in social30.PAIR:
            question += "如有需要，可另加 message 字符串给对方留言。"
        if key in social30.PAIR:
            question += "另可用 outing 自选活动 " + "、".join(menu["outings"]) + "。"
    question += (
        '如决定撤回，回复 {"cancel":true}。不要输出嵌套对象或重复资料。\nReturn JSON only: '
        + policy.encode(template)
    )
    return render(facts, options, direction, question)


def check_pledge(key, text):
    """Reject explicit contradicting promises. Never infer a transfer from prose."""
    pattern = r"(不(?:会|能|愿|再)?|没法|无法)?(?:赠送|送给|转给|赠|给|送|支付|转|提供|捐助)(?:你|您|对方)?\s*([0-9.零一二两三四五六七八九十百]+)\s*(币|餐)"
    for denial, amount, unit in re.findall(pattern, text):
        same = (key == "pledgeMeal" and unit == "餐" and amount in ("一", "1")) or (
            key == "pledgeCash" and unit == "币" and amount in ("五", "5")
        )
        if same == bool(denial):
            raise ValueError("正文与所选承诺的物品或数量冲突，请修正正文或撤回")
