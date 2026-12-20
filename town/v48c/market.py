"""Remind the resident which food quantities really exist without changing any options."""

import json

from ..v45 import choice
from ..v48b import retry


def question(key, original, attempt=1):
    form = retry.question(key, original, attempt)
    if attempt == 1 or not key.endswith("/market"):
        return form
    obs = json.loads(form.messages[1]["content"])
    valid = [row["pick"] for row in obs["选项"]]
    if set(valid) != form.aliases.keys() or len(valid) != len(form.aliases):
        raise ValueError("晚市可选份数与题面不一致")
    instruction = (
        "pick只能从本次清单原样复制一个值。已有餐数、目标餐数、余额和其他栏编号都不能填入pick。"
    )
    if set(valid) == {"pass", "0"}:
        instruction += "本次没有正数份食材可选。0表示不补食材，pass表示本次不参与。"
    form.messages[0]["content"] += instruction
    end = {
        "本次作答序号": attempt,
        "pick全部可选值": valid,
        "要求": instruction + "其他字段按原规则独立选择。只返回一个扁平JSON对象。",
    }
    if attempt >= 3:
        end["逐项核对"] = [{"pick": row["pick"], "行动": row["行动"]} for row in obs["选项"]]
    obs["请作答"] = end
    choice.encode_observation(form.messages, obs)
    return form
