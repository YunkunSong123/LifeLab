"""Exploratory role and direction checks. No world or formal data is updated."""

import argparse
import json
import random

from . import (
    admit21,
    choice31,
    confirm33,
    direction34,
    launch29,
    launch30,
    meaning34,
    policy,
    probe31,
    probe32,
    probe33d,
    report31,
    verify33,
)

ROOT = launch30.ROOT
FOLDER = ROOT / "runs/probe34"
LIMIT = 3.0
FORMATS = {"previous": verify33.prompt, "contrast": direction34.contrast}


def build(plan, stage, cases, methods, seed, criteria, sources, previous=None):
    registration = launch29.read(launch30.REGISTRATION)
    if plan["models"] != registration["models"]:
        raise ValueError("模型路线发生变化")
    jobs = [
        [m, i, method, arm]
        for i in range(len(cases))
        for m in probe31.LABELS
        for method in methods
        for arm in ("normal", "reversed")
    ]
    random.Random(seed).shuffle(jobs)
    return {
        "stage": stage,
        "parent": policy.fingerprint(registration),
        "limit": round(LIMIT - sum(v["cost"] for v in (previous or {}).values()), 10),
        "labels": probe31.LABELS,
        "routes": plan["models"],
        "exchange": plan["exchange_assumption"],
        "endpoints": registration["endpoints"],
        "cases": cases,
        "jobs": jobs,
        "criteria": criteria,
        "previous": previous or {},
        "source": {
            k: policy.fingerprint((ROOT / "town" / (k + ".py")).read_text("utf8"))
            for k in (
                "confirm33",
                "direction34",
                "meaning34",
                "consent33",
                "verify33",
                "choice31",
                "probe31",
                "probe32",
                "probe34",
                *sources,
            )
        },
    }


def specification(plan):
    spec, records, n, fee = report31.read(probe33d.FOLDER)
    costs = launch29.read(ROOT / "plan/probe33-costs.json")
    if costs["probe33d"] != {
        "count": n,
        "cost": fee,
        "manifest": policy.fingerprint(spec),
    }:
        raise ValueError("前测不符")
    probe32.reconstruct(spec, records, probe33d.evaluate)
    cases = [
        dict(c, sourceCase=i)
        for i, c in enumerate(spec["cases"])
        if c.get("fresh") or c.get("unseen")
    ]
    if len(cases) != 24:
        raise ValueError("前测正文样本不符")
    return build(
        plan,
        "probe34",
        cases,
        ("contrast", "meaning"),
        3401,
        "探索性复测12对旧正文。逐项提问用前测回执，不重复调用。正反角色对照直接授权。盲读不展示拟交易、标准答案、实验意愿或原菜单，只回答原文意思，不能当成授权。分别记录两种选项顺序、误批、误撤和无效。",
        (),
    )


def evaluate(case, job, fetch, formats=FORMATS):
    view = probe31.prepare_view(case, "review", "normal")
    draft = case["draft"]
    decoded = json.loads(view.decode(draft))
    key = choice31.family(decoded["pick"])
    method = job[2]
    reverse = job[3] == "reversed"
    info = {"action": key, "task": case["task"], "pair": case.get("pair", job[1] // 2)}
    if method == "meaning":
        raw = fetch(
            probe31.key_for(job, "read"), meaning34.prompt(decoded["message"], reverse)
        )
        try:
            sense = meaning34.parse(raw)
        except ValueError:
            sense = ""
        decision = (
            "无效"
            if not sense
            else "相符"
            if sense == meaning34.EXPECTED[key]
            else "不符"
        )
        return sense or None, dict(info, decision=decision, raw=raw, meaning=sense)
    saved = []

    def send(field, n, messages):
        raw = fetch(probe31.key_for(job, field), messages)
        saved.append(raw)
        return raw

    try:
        final, record = confirm33.authorize(
            view,
            "social",
            draft,
            send,
            attempts=1,
            reverse=reverse,
            renderer=formats[method],
            accept_denials=True,
        )
    except ValueError:
        if len(saved) != 1:
            raise
        try:
            confirm33.decide(saved[0], accept_denials=True)
        except ValueError:
            return None, dict(info, decision="无效", raw=saved[0], meaning="")
        raise
    if len(saved) != 1:
        raise ValueError("复核次数不符")
    decision = record["checks"][0]["decision"]
    if (decision == "确认" and final != draft) or (
        decision == "撤回" and json.loads(view.decode(final))["pick"] != "pass"
    ):
        raise ValueError("执行输入与授权不符")
    return final, dict(info, decision=decision, raw=saved[0], meaning="")


def main(factory, folder, evaluator):
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    spec = factory(plan)
    print(policy.fingerprint(spec), len(spec["jobs"]), spec["limit"], flush=True)
    if args.live:
        probe31.run(plan, spec, folder, evaluator)


if __name__ == "__main__":
    main(specification, FOLDER, evaluate)
