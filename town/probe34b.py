"""Independent paired test of sender scope plus the original explicit approval gate."""

import json
from copy import deepcopy

from . import (
    choice31,
    confirm33,
    launch29,
    policy,
    probe31,
    probe32,
    probe33d,
    probe34,
    report31,
    scenes34,
    scope34,
)

FOLDER = probe34.ROOT / "runs/probe34b"


def specification(plan):
    prior, records, n, cost = report31.read(probe34.FOLDER)
    probe32.reconstruct(prior, records, probe34.evaluate)
    previous = {
        "probe34": {"manifest": policy.fingerprint(prior), "count": n, "cost": cost}
    }
    archive = launch29.read(probe33d.FOLDER / "manifest.json")
    cases = scenes34.cases(plan)
    if (
        policy.fingerprint(cases)
        != "3051a532332edbb6b9d73d9a5ae7f8a469d65568885f80b663e92972a9383045"
    ):
        raise ValueError("独立样本变更")
    for i, c in enumerate(archive["cases"]):
        if c["task"] != "archive":
            continue
        c = deepcopy(c)
        # A formal resident has no experimenter-provided instruction.
        obs = json.loads(c["messages"][1]["content"])
        obs.pop("本人本次意愿", None)
        c["messages"][1]["content"] = policy.encode(obs)
        c.update(pair=i, archiveIndex=i)
        cases.append(c)
    spec = probe34.build(
        plan,
        "probe34b",
        cases,
        ("previous", "scoped"),
        3402,
        "冻结12对独立新正文及旧61份真实交易草稿。新题每模型各两序，各24相符与24冲突。配对上一版。目标为同时降低冲突获批、减少相符未获批，报告各模型和顺序一致性，分开统计格式重答、取消和明确撤回。旧稿移除额外实验意愿，仅由原模型测试，不能把全部当作有标准答案。不得在看到留出题后修改再按独立验证报告。",
        ("scope34", "scenes34", "probe34b"),
        previous,
    )
    if spec["parent"] != prior["parent"]:
        raise ValueError("前后候选登记不一致")
    spec["jobs"] = [
        job
        for job in spec["jobs"]
        if cases[job[1]]["task"] != "archive" or job[0] == cases[job[1]]["sourceModel"]
    ]
    return spec


def evaluate(case, job, fetch, *, protocol=None):
    view = probe31.prepare_view(case, "review", "normal")
    draft = case["draft"]
    reverse = job[3] == "reversed"
    saved = []

    def send(field, n, messages):
        raw = fetch(probe31.key_for(job, f"{field}/{n}"), messages)
        saved.append(raw)
        return raw

    if job[2] == "previous":
        kwargs = {
            "accept_denials": True,
            "renderer": probe34.FORMATS["previous"],
            "reverse": reverse,
        }
        final, record = confirm33.authorize(view, "social", draft, send, **kwargs)
        check, _ = confirm33.replay(view, "social", draft, record, **kwargs)
    else:
        final, record = scope34.authorize(
            view, "social", draft, send, reverse=reverse, protocol=protocol
        )
        check, _ = scope34.replay(
            view, "social", draft, record, reverse=reverse, protocol=protocol
        )
    decoded = json.loads(view.decode(draft))
    family = choice31.family(decoded["pick"])
    decision = record["checks"][0]["decision"]
    if (
        check != final
        or (decision == "确认" and final != draft)
        or (decision != "确认" and json.loads(view.decode(final))["pick"] != "pass")
    ):
        raise ValueError("确认回放不一致")
    scope = record.get("scope34", {})
    return final, {
        "action": family,
        "task": case["task"],
        "pair": case["pair"],
        "decision": decision,
        "selected": scope.get("selected", ""),
        "scopeAttempts": len(scope.get("attempts", [])),
        "confirmAttempts": len(record["checks"][0]["attempts"]),
        "answers": policy.encode(saved),
    }


if __name__ == "__main__":
    probe34.main(specification, FOLDER, evaluate)
