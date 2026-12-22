"""Simulate decisions without a provider."""

import json

from .. import launch41, offline44, policy
from ..v45 import offline


def simulate(route, body):
    text = body["messages"][1]["content"]
    if not text.startswith("{") or ('"服务选项":' not in text and '"本人账本":' not in text):
        return offline44.simulate_reply(route, body)
    obs = json.loads(text)
    if "服务选项" in obs:
        options = {item["服务"]: item["编号"] for item in obs["服务选项"]}
        answer = {"extra": options[offline.DECLINE]}
    else:
        answer = offline.inline_answer(obs)
        leisure = obs["可选顶层字段及合法值"].get("leisure")
        if leisure:
            answer["leisure"] = leisure[0]["编号"]
    receipt = launch41.offline_reply(route, {"messages": [{}, {"content": ""}]})
    return dict(receipt, raw=policy.encode(answer))
