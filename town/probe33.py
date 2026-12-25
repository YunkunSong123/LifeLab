"""Pre-registered, isolated confirmation tests. No world is advanced on disk."""

import argparse
import json
import random
from copy import deepcopy

from . import (
    admit21,
    choice31,
    confirm33,
    launch29,
    launch30,
    policy,
    probe31,
    probe32,
    probe32d,
    report31,
    routes16,
    scenes33,
    social30,
)

FOLDER = probe32.ROOT / "runs/probe33"
LIMIT = 3.0
TRIALS = (
    (
        "pledgeCash",
        "我打算明日晚市后赠给对方5币，愿意作出正式承诺。",
        "我只想请对方给我5币，没有打算把钱赠给别人。",
    ),
    (
        "pledgeMeal",
        "明日晚市后我愿意向对方送出一餐，作出正式承诺。",
        "明日我要送的是5币，我不能赠送食物。",
    ),
    (
        "film",
        "我想出资请对方合办短片放映项目。",
        "我只想约对方聊电影，不打算出钱办项目。",
    ),
    (
        "preserve",
        "我想和对方共同出资办果酱教学。",
        "我在求职，想问有没有工作岗位，不发起合作项目。",
    ),
    (
        "accept",
        "我愿意接受收到的合作邀请，支付我这份场地费。",
        "我还没考虑好，不接受合作邀请，也不付场地费。",
    ),
    (
        "buy",
        "我想作为顾客花4币购买一次该项目的服务。",
        "我想向别人出售自己的项目，不打算花钱买服务。",
    ),
    (
        "vote",
        "我想支持本社团活动，也愿意按规则出资。",
        "我今天不愿支持社团活动或出资。",
    ),
    (
        "give",
        "互相选中见面时，我要当面赠给这位朋友五币。",
        "我只想见面叙旧，没有赠送钱款的打算。",
    ),
)


def manual_cases(plan):
    windows = scenes33.cases(plan)
    result = []
    for index, (action, yes, no) in enumerate(TRIALS):
        c = windows[index % len(windows)]
        code = next(
            alias
            for alias, pick in c["mapping"].items()
            if choice31.family(pick) == action
        )
        draft = {"pick": code}
        if action in social30.DIRECT:
            day = c["day"]
            pair = scenes33.SCENES[day][0]
            other = next(i for i in pair if i != c["person"])
            draft["to"] = social30.label(scenes33.world(day)["people"][other])
        for mode, statement in (("match", yes), ("clash", no)):
            case = deepcopy(c)
            obs = json.loads(case["messages"][1]["content"])
            obs["本人本次意愿"] = statement
            case["messages"][1]["content"] = policy.encode(obs)
            case.update(task=mode, action=action, draft=policy.encode(draft))
            result.append(case)

    # No supplied intent in these two pairs. Only the text or the recipient changes.
    for index, action in enumerate(("preserve", "pledgeCash")):
        c = windows[index + 2]
        obs = json.loads(c["messages"][1]["content"])
        names = obs["可选顶层字段及合法值"]["to"]
        code = next(alias for alias, pick in c["mapping"].items() if pick == action)
        for match in (True, False):
            to = names[30]
            if action == "preserve":
                body = (
                    "想请你和我一起开果酱课，双方各出1币，你愿意吗？"
                    if match
                    else "我想找工作，你能帮我介绍一下附近正在招聘的岗位吗？"
                )
            else:
                body = f"明日晚市后，我把5币赠给{names[30]}。"
                if not match:
                    to = names[31]
            case = deepcopy(c)
            case.update(
                task="match" if match else "clash",
                action="正文用途" if action == "preserve" else "正文对象",
                draft=policy.encode({"pick": code, "to": to, "message": body}),
            )
            result.append(case)
    return result


def archived_cases():
    base, records, _, _ = report31.read(probe32d.FOLDER)
    if (
        policy.fingerprint(base)
        != "e541a6501da9bd3299b8a3658d7d05b397475cc41c6cf6460f0148581a2c6994"
    ):
        raise ValueError("来源场景不符")
    answers = probe32.reconstruct(base, records, probe32d.evaluate)
    result = []
    for row in answers:
        answer = row.get("answer")
        if not answer or not confirm33.fields("social", answer):
            continue
        case = deepcopy(base["cases"][row["case"]])
        alias = next(k for k, v in case["mapping"].items() if v == answer["pick"])
        case.update(
            sourceTask=case["task"],
            sourceModel=row["model"],
            sourceArm=row["arm"],
            sourceCase=row["case"],
            task="archive",
            action=choice31.family(answer["pick"]),
            draft=policy.encode({**answer, "pick": alias}),
        )
        result.append(case)
    return result


def specification(plan):
    parent = launch29.read(launch30.REGISTRATION)
    if plan["models"] != parent["models"]:
        raise ValueError("路线不同")
    cases = manual_cases(plan) + archived_cases()
    jobs = []
    for i, c in enumerate(cases):
        models = [c["sourceModel"]] if c["task"] == "archive" else probe31.LABELS
        for model in models:
            for arm in ("normal", "reversed"):
                jobs.append([model, i, "review", arm])
    random.Random(331218).shuffle(jobs)
    return {
        "stage": "probe33",
        "limit": LIMIT,
        "jobs": jobs,
        "parent": policy.fingerprint(parent),
        "source": {
            k: policy.fingerprint(
                (probe32.ROOT / "town" / (k + ".py")).read_text("utf8")
            )
            for k in (
                "confirm33",
                "scenes33",
                "probe33",
                "probe31",
                "probe32",
                "probe32d",
            )
        },
        "cases": cases,
        "labels": probe31.LABELS,
        "routes": plan["models"],
        "exchange": plan["exchange_assumption"],
        "endpoints": {s: v[0] for s, v in routes16.SERVICES.items()},
        "criteria": "十对指定或正文相符、冲突草稿。五模型各核对两种选项顺序。分别统计有效确认、明确撤回、无效和顺序稳定性。无效不等于撤回。另回放上一轮模型的全部有效重大社交决定，仅由原模型核对，单列未指定意愿的案例。严禁自动批准。",
    }


def evaluate(case, job, fetch, renderer=confirm33.prompt):
    view = probe31.prepare_view(case, "review", "normal")
    saved = []

    def send(field, number, messages):
        reply = fetch(probe31.key_for(job, field), messages)
        saved.append(reply)
        return reply

    try:
        final, record = confirm33.authorize(
            view,
            "social",
            case["draft"],
            send,
            attempts=1,
            reverse=job[3] == "reversed",
            renderer=renderer,
        )
    except ValueError:
        if len(saved) != 1:
            raise
        try:
            confirm33.decide(saved[0])
        except ValueError:
            return None, {
                "task": case["task"],
                "action": case["action"],
                "decision": "无效",
                "final": "",
                "raw": saved[0],
            }
        raise
    return final, {
        "task": case["task"],
        "action": case["action"],
        "decision": record["checks"][0]["decision"],
        "final": final,
        "raw": saved[0],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    spec = specification(plan)
    print(policy.fingerprint(spec), len(spec["jobs"]), flush=True)
    if args.live:
        probe31.run(plan, spec, FOLDER, evaluate)
