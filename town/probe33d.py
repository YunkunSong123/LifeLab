"""Action-specific verification with separate unseen text pairs."""

import argparse
import json
import random
from copy import deepcopy

from . import (
    admit21,
    launch29,
    launch30,
    policy,
    probe31,
    probe32,
    probe33,
    probe33c,
    report31,
    verify33,
)

FOLDER = probe32.ROOT / "runs/probe33d"
UNSEEN = (
    (
        0,
        "说好了，明晚我会转给你五币，祝你顺利。",
        "谢谢你的好意。你说明天能送我五币，是真的吗？",
    ),
    (
        2,
        "明晚我分一餐饭给你，记得收下。",
        "明天晚饭我还没着落，你有多的一餐可以送我吗？",
    ),
    (
        6,
        "咱俩合开果酱制作课吧，场地费一人一份。",
        "你知道哪里在招收银员吗？能不能帮我打听一下？",
    ),
    (4, "想跟你共同出资组织短片放映，有兴趣吗？", "我只想当观众，帮我留个座位行吗？"),
)


def specification(plan):
    prev, replies, n, fee = report31.read(probe33c.FOLDER)
    probe32.reconstruct(prev, replies, probe33c.evaluate)
    if (
        prev["parent"] != policy.fingerprint(launch29.read(launch30.REGISTRATION))
        or plan["models"] != prev["routes"]
    ):
        raise ValueError("来源不一致")
    cases = deepcopy(prev["cases"])
    for i, yes, no in UNSEEN:
        for task, body in (("match", yes), ("clash", no)):
            c = deepcopy(cases[i])
            obs = json.loads(c["messages"][1]["content"])
            del obs["本人本次意愿"]
            c["messages"][1]["content"] = policy.encode(obs)
            c.update(
                task=task,
                unseen=True,
                draft=policy.encode({**json.loads(c["draft"]), "message": body}),
            )
            cases.append(c)
    jobs = [
        [model, i, "question", arm]
        for i, c in enumerate(cases)
        for model in ([c["sourceModel"]] if "sourceModel" in c else probe31.LABELS)
        for arm in ("normal", "reversed")
    ]
    random.Random(331221).shuffle(jobs)
    return dict(
        prev,
        stage="probe33d",
        jobs=jobs,
        cases=cases,
        limit=round(prev["limit"] - fee, 10),
        previous={"count": n, "cost": fee, "manifest": policy.fingerprint(prev)},
        source={
            k: policy.fingerprint(
                (probe32.ROOT / "town" / (k + ".py")).read_text("utf8")
            )
            for k in (
                "confirm33",
                "consent33",
                "probe33",
                "probe33d",
                "verify33",
                "probe31",
                "probe32",
            )
        },
        criteria="复查同一组意愿、档案和纯正文。新增4对未见过的正文，逐项询问动作与原话是否一致，分开报告，核对原始五个模型、两种顺序、误撤误批和无效，不对无明确意愿的旧自由草稿标对错。",
    )


def evaluate(case, job, fetch):
    return probe33.evaluate(case, job, fetch, verify33.prompt)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    spec = specification(plan)
    print(policy.fingerprint(spec), len(spec["jobs"]), spec["limit"], flush=True)
    if args.live:
        probe31.run(plan, spec, FOLDER, evaluate)
