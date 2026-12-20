"""Exercise both name-based forms in temporary worlds, including reset and replay."""

import argparse
import json
from copy import deepcopy
from unittest.mock import patch

from .. import admit21, batch21, launch44, offline44
from ..v45 import offline
from ..v45.offline import inline_answer as old_answer
from . import grouped, menu


def simulated(obs):
    if "今晚用餐" in obs or ("选项" in obs and obs["选项"][0]["pick"].isdigit()):
        return old_answer(obs)
    if "pick 主行动单选" in obs:
        obs["选项"] = obs.pop("pick 主行动单选")
        if "leisure 休闲单选" in obs:
            obs["可选顶层字段及合法值"]["leisure"] = obs.pop("leisure 休闲单选")
    # Apply the old synthetic strategy on indices and send back only the visible names.
    numbered = deepcopy(obs)
    actions = obs["选项"]
    leisure = obs["可选顶层字段及合法值"].get("leisure", [])
    for index, row in enumerate(numbered["选项"]):
        row["编号"] = index
    for index, row in enumerate(numbered["可选顶层字段及合法值"].get("leisure", [])):
        row["编号"] = index
    answer = offline44.daily(numbered)
    answer["pick"] = actions[answer["pick"]]["pick"]
    if "leisure" in answer:
        answer["leisure"] = leisure[answer["leisure"]]["leisure"]
    return answer


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("variant", choices=("names", "compare", grouped.VARIANT, grouped.CODE_CUE))
    args = parser.parse_args()
    plan = admit21.plan21()
    spec = launch44.candidate(plan)
    seed = 470314
    spec["assignments"][str(seed)] = batch21.AgentSession(100, seed, plan=plan).routes
    spec["decisionProtocol"].update(split45=True, inline45=True, names47=args.variant)
    install = menu.protocol if args.variant in menu.VARIANTS else grouped.protocol
    with install(args.variant), patch.object(offline, "inline_answer", simulated):
        result = offline.check(plan, spec, seed)
    print(json.dumps(dict(result, variant=args.variant), ensure_ascii=False))


if __name__ == "__main__":
    main()
