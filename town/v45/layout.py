"""0.45b keeps the identifier in its own row and uses actual quantities for food."""

import json
from contextlib import contextmanager
from dataclasses import dataclass
from unittest.mock import patch

from .. import choice31, policy
from . import choice
from .choice import primary_reply as numbered_reply, question as numbered_question


@dataclass
class QuantityQuestion(choice.Question):
    aliases: dict


def question(key, original, attempt=1):
    work = key.endswith("/work")
    form = numbered_question(key, original, attempt, split=not work)
    messages = form.messages
    obs = json.loads(messages[1]["content"])
    instruction = messages[0]["content"]
    # No extra list of bare codes. Every legal code occurs next to its meaning.
    if work:
        for item in obs["选项"]:
            item["pick"] = item.pop("编号")
        for item in obs["可选顶层字段及合法值"].get("leisure", []):
            item["leisure"] = item.pop("编号")
        obs["请作答"] = (
            "主行动栏只抄所选行的pick值。"
            + ("休闲栏只抄所选行的leisure值。" if form.leisure else "")
            + "只输出一个JSON对象，禁止数组。"
        )
    else:
        # Only the visible food field uses quantities. Settlement still needs
        # the exact original alias to preserve all checks, including consent.
        aliases = {}
        for row in obs["选项"]:
            quote = row.get("预览")
            if quote is None:
                if not row["行动"].startswith("本次不参与"):
                    raise ValueError("无法识别未提供预览的晚市选项")
                value = "pass"
            else:
                added = quote["如足量到手共可供餐"] - obs["今晚用餐"]["家中可吃餐数"]
                if added < 0 or added % 3:
                    raise ValueError("购粮份数与预览不符")
                value = str(added // 3)
            if value in aliases:
                raise ValueError("晚市份数重复")
            aliases[value] = row.pop("编号")
            row["pick"] = value
        form = QuantityQuestion(messages, form.leisure, form.fields, form.services, aliases)
        instruction = instruction.replace("主行动编号", "食材份数或pass").replace(
            "把占位文字换成所选的一个编号字符串。", "pick只填所选行的份数或pass。"
        ).replace("选任何份数（含不补食材）有可用服务时", "只要有可用服务，")
        meal = obs["今晚用餐"]
        obs["请作答"] = (
            f"今天已吃{meal['今天已吃']}餐，家里还可吃{meal['家中可吃餐数']}餐。"
            "食材每份3餐。pick只填所选行的值，份数按实际数量填写。"
            "只输出一个JSON对象，禁止数组。"
        )
    if attempt > 1:
        instruction += "上次回答无效，重新核对字段与本题可选值，每栏限选一项。"
    messages[0]["content"] = instruction
    choice.encode_observation(messages, obs)
    return form


def primary_reply(raw, form, market):
    if not isinstance(form, QuantityQuestion):
        return numbered_reply(raw, form, market)
    if not policy.valid_size(raw, None):
        return raw
    try:
        answer = choice31.parse(raw)
    except ValueError:
        return raw
    value = answer.get("pick")
    if type(value) not in (str, int) or str(value) not in form.aliases:
        return "{}"
    answer["pick"] = form.aliases[str(value)]
    return numbered_reply(policy.encode(answer), form, True)


@contextmanager
def protocol():
    """Install only for isolated 0.45b runs, including replay in the same process."""
    with patch.object(choice, "question", question), patch.object(choice, "primary_reply", primary_reply):
        yield
