"""Replay and interrupted recovery of the split decisions in throwaway worlds."""

import argparse
import hashlib
import json
from contextlib import nullcontext
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from .. import admit21, launch21, launch41, launch44, menu41, offline44, policy
from . import layout
from .choice import DECLINE, SplitSession


def inline_answer(obs):
    """Answer only with the values visible on the 0.45b sheet."""
    if "今晚用餐" in obs:
        values = {item["pick"] for item in obs["选项"]}
        return {"pick": "1" if "1" in values else "pass"}
    copy = deepcopy(obs)
    for item in copy["选项"]:
        item["编号"] = item["pick"]
    for item in copy["可选顶层字段及合法值"].get("leisure", []):
        item["编号"] = item["leisure"]
    return offline44.daily(copy)


def check(plan, spec, seed):
    services = []
    original = offline44.simulate_reply

    def simulator(route, body):
        text = body["messages"][1]["content"]
        if text.startswith("{") and '"本人账本":' in text and spec["decisionProtocol"].get("inline45"):
            receipt = launch41.offline_reply(route, {"messages": [{}, {"content": ""}]})
            return dict(receipt, raw=policy.encode(inline_answer(json.loads(text))))
        if not text.startswith("{") or '"服务选项":' not in text:
            return original(route, body)
        obs = json.loads(text)
        actor = int(obs["本人"].split("#")[-1])
        options = {item["服务"]: item["编号"] for item in obs["服务选项"]}
        selection = "日用品" if actor % 2 and "日用品" in options else DECLINE
        services.append(selection)
        receipt = launch41.offline_reply(route, {"messages": [{}, {"content": ""}]})
        return dict(receipt, raw=policy.encode({"extra": options[selection]}))

    with patch.object(menu41, "MenuSession", SplitSession), patch.object(
        offline44, "simulate_reply", simulator
    ):
        result = offline44.check(plan, spec, seed)
    declined = services.count(DECLINE)
    if not 0 < declined < len(services):
        raise AssertionError("未同时覆盖加购和拒绝加购")
    return dict(result, services=len(services), declined=declined)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--inline", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    spec = launch44.candidate(plan)
    spec["decisionProtocol"]["split45"] = True
    spec["decisionProtocol"]["inline45"] = args.inline
    spec["revision45"] = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in Path(__file__).parent.glob("*.py")
    }
    with layout.protocol() if args.inline else nullcontext():
        for seed in launch21.STAGES["formal"][0]:
            print(json.dumps(check(plan, spec, seed), ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
