"""Keep all 0.48 options, permissions, codes, order and first attempts identical."""

import json
from contextlib import contextmanager
from unittest.mock import patch

from ..v45 import choice, layout
from ..v48 import audit, session

original_question = layout.question
original_arrange = session.arrange


def question(key, original, attempt=1):
    form = original_question(key, original, attempt)
    if attempt == 1 or not key.endswith("/work"):
        return form
    obs = json.loads(form.messages[1]["content"])
    instruction = (
        "pick只能填主行动行的三位数字。两位编号属于其他字段，不能填进pick。"
        "请根据处境自主决定，顺序不代表优先级。"
    )
    if form.leisure:
        instruction += "leisure只填休闲行的两位数字。"
    if attempt >= 3:
        for field in form.fields:
            for row in obs["可选顶层字段及合法值"][field]:
                row[field] = row.pop("编号")
        instruction += "每个编号只用于同行同名字段。合法的可选字段仍可填写。"
    form.messages[0]["content"] += instruction
    # The exact lists have to be built *after* the balanced permutation.
    obs["请作答"] = {"本次作答序号": attempt}
    choice.encode_observation(form.messages, obs)
    return form


def arrange(obs, work_codes, leisure_codes, planned):
    shown = original_arrange(obs, work_codes, leisure_codes, planned)
    end = obs.get("请作答")
    if "work" not in shown or not isinstance(end, dict):
        return shown
    end["pick三位编号单选"] = [code for _, code in shown["work"]]
    if "leisure" in shown:
        end["leisure两位编号单选"] = [code for _, code in shown["leisure"]]
    if end["本次作答序号"] >= 4:
        end["主行动核对"] = [{"行动": row["行动"], "pick": row["pick"]} for row in obs["选项"]]
        if "leisure" in shown:
            end["休闲核对"] = [{"活动": name, "leisure": code} for name, code in shown["leisure"]]
    end["回答要求"] = (
        "pick只抄上面三位编号中的一个。不要填工时、目标、休闲或其他两位编号。"
        + ("leisure从休闲编号中另选一个。" if "leisure" in shown else "")
        + "只回复一个扁平JSON对象，每栏单选，不要数组。"
    )
    return shown


@contextmanager
def protocol():
    with (
        patch.object(layout, "question", question),
        patch.object(session, "arrange", arrange),
        patch.object(audit, "arrange", arrange),
    ):
        yield
