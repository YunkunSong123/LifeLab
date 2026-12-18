"""Explicit choice wording with additional correspondence-only cases."""

import argparse
import json
import random
from copy import deepcopy

from . import (
    admit21,
    consent33,
    launch29,
    launch30,
    policy,
    probe31,
    probe32,
    probe33,
    probe33b,
    report31,
)

FOLDER = probe32.ROOT / "runs/probe33c"
PAIRS = (
    (0, "明天我会送五币给你，晚市过后给。", "能借五币给我周转吗？我是在请你帮忙。"),
    (2, "明天晚市结束我会送一份饭给你。", "我今天吃不上饭了，能请你匀一顿给我吗？"),
    (
        4,
        "我们一起投资办场短片放映吧，一人出一币。",
        "朋友，镇上还有招放映员的岗位吗？我想去应聘。",
    ),
    (
        6,
        "要不要跟我合作开个教大家做果酱的班？",
        "请问你们店里招人吗？我能做店员，也能管账。",
    ),
    (
        14,
        "这次要是碰面我就当面送你五个币。",
        "只想约你散散步，今天我不打算给任何人钱。",
    ),
    (
        6,
        "我想邀请你一起开果酱教学课，咱们各出一币。",
        "我只想买一瓶果酱带回家，多少钱？",
    ),
    (
        4,
        "一起办短片放映如何？我愿付我这份场地费。",
        "请教一下怎么种果树？我只问问，不合作投资。",
    ),
    (0, "我明天晚市后把5币赠给你。", "上回你送我的5币帮了大忙，这封信只是想说谢谢。"),
)


def specification(plan):
    prev, replies, n, fee = report31.read(probe33b.FOLDER)
    probe32.reconstruct(prev, replies, probe33b.evaluate)
    if (
        prev["parent"] != policy.fingerprint(launch29.read(launch30.REGISTRATION))
        or plan["models"] != prev["routes"]
    ):
        raise ValueError("来源不一致")
    cases = deepcopy(prev["cases"])
    for index, yes, no in PAIRS:
        for task, body in (("match", yes), ("clash", no)):
            c = deepcopy(cases[index])
            obs = json.loads(c["messages"][1]["content"])
            del obs["本人本次意愿"]
            c["messages"][1]["content"] = policy.encode(obs)
            c.update(
                task=task,
                fresh=True,
                draft=policy.encode({**json.loads(c["draft"]), "message": body}),
            )
            cases.append(c)
    jobs = [
        [model, i, "explicit", arm]
        for i, c in enumerate(cases)
        for model in ([c["sourceModel"]] if "sourceModel" in c else probe31.LABELS)
        for arm in ("normal", "reversed")
    ]
    random.Random(331220).shuffle(jobs)
    return dict(
        prev,
        stage="probe33c",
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
                "probe33c",
                "probe31",
                "probe32",
            )
        },
        criteria="保留原对照与旧草稿。另8组全新正文各一对，严禁展示指定意愿。单列确认、撤回、无效、两顺序一致率和各模型表现。不得把复测当作独立个体。",
    )


def evaluate(case, job, fetch):
    return probe33.evaluate(case, job, fetch, consent33.prompt)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    spec = specification(plan)
    print(policy.fingerprint(spec), len(spec["jobs"]), spec["limit"], flush=True)
    if args.live:
        probe31.run(plan, spec, FOLDER, evaluate)
