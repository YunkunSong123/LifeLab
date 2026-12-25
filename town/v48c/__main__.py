"""Run 0.48c. The default command reads the verified candidate without sending anything."""

import json
import sys
import tempfile
from pathlib import Path

from .. import admit21, launch41, launch44, offline44, policy
from ..v45 import offline
from ..v48 import __main__ as runner
from ..v48 import study
from . import recovery


def rehearse():
    """Check compatibility of every inherited receipt using a disposable journal."""
    plan = admit21.plan21()
    spec = study.candidate(plan)
    covered = []

    def simulated(route, body):
        text = body["messages"][1]["content"]
        if not text.startswith("{") or not ('"本人账本":' in text or '"服务选项":' in text):
            covered.append("other")
            return offline44.simulate_reply(route, body)
        obs = json.loads(text)
        if "服务选项" in obs:
            code = next(item["编号"] for item in obs["服务选项"] if item["服务"] == "不加购")
            answer = {"extra": code}
        elif isinstance(obs.get("请作答"), dict):
            if obs["请作答"]["pick全部可选值"] != ["0", "pass"]:
                raise ValueError("晚市可选值和原始题面不符")
            fields = obs["可选顶层字段及合法值"]
            answer = {"pick": "0", "leisure": fields["leisure"][0]["编号"]}
        else:
            answer = offline.inline_answer(obs)
            if "leisure" in obs["可选顶层字段及合法值"]:
                answer["leisure"] = obs["可选顶层字段及合法值"]["leisure"][0]["编号"]
        covered.append(tuple(answer))
        template = launch41.offline_reply(route, {"messages": [{}, {"content": ""}]})
        return dict(template, raw=policy.encode(answer))

    with study.runtime(), tempfile.TemporaryDirectory(prefix="LifeLab48c-") as directory:
        trial = launch44.trial_spec(spec, offline_seed=210801)
        folder = Path(directory)
        recovery.preload(folder, trial)
        launch44.dispatch(plan, trial, folder, simulator=simulated)
        recovery.verify_prefix(folder)
        proof = launch44.verification(folder, trial)
        audit = study.audit.analyze(folder, folder / "check")["210801"]
        if ("pick", "leisure") not in covered or proof["calls"] != len(covered) + spec["retry48c"][
            "retained"
        ]:
            raise ValueError("出现重复请求或未核对的回执")
        print(
            "核对原始回执", spec["retry48c"]["retained"], "模拟新增", len(covered), audit["audit"]
        )


if __name__ == "__main__":
    with recovery.version():
        if sys.argv[1:] == ["--rehearse"]:
            rehearse()
        else:
            runner.main()
