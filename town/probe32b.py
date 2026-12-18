"""Out-of-sample paired comparison of two social action menus, with no study writes."""

import argparse
import json
import random
from contextlib import closing
from copy import deepcopy
from itertools import product

from . import (
    admit21,
    behavior30,
    choice31,
    identity32,
    launch28,
    launch29,
    launch30,
    menu32,
    plain31,
    policy,
    probe31,
    probe32,
    report31,
    scenes32,
    server,
    social30,
)

FOLDER = probe32.ROOT / "runs/probe32b"
METHODS = ("plain", "rows")
ORDERS = ("normal", "repeat", "actions")


def with_history(cases):
    """Expose one authentic, previously delivered letter to its actual recipient."""
    output = []
    with closing(behavior30.source()) as db:
        for i, case in enumerate(cases[:12]):
            w = scenes32.world(case["day"])
            person = w["people"][case["person"]]
            if not person.get("letters"):
                continue
            day, name, body = person["letters"][-1]
            frame = server.unpack(
                db.execute(
                    "SELECT model FROM frames WHERE id=1 AND day=?", (day,)
                ).fetchone()[0]
            )
            events = [
                e
                for e in frame["evidence"]
                if e["kind"] == "message"
                and e["peer"] == person["id"]
                and e["text"] == body
                and w["people"][e["actor"]]["name"] == name
            ]
            if len(events) != 1 or day >= case["day"]:
                raise ValueError("不能核实历史来信")
            peer = events[0]["actor"]
            sender = social30.label(w["people"][peer])
            variant = deepcopy(case)
            obs = json.loads(variant["messages"][1]["content"])
            if obs["来信"] or sender not in obs["可选顶层字段及合法值"]["to"]:
                raise ValueError("收件状态异常")
            obs["来信"] = [[day, sender, "过去收到的邀约附信", body]]
            obs["本人对近期发信人的信任"] = {
                sender: person["links"].get(str(peer), {}).get("t", 50)
            }
            variant["messages"][1]["content"] = policy.encode(obs)
            variant.update(task="history", original=i, sender=sender)
            output.append(variant)
    return output


def specification(plan):
    prior, records, n, fee = report31.read(probe32.FOLDER)
    probe32.reconstruct(prior, records, probe32.evaluate)
    if (
        prior["parent"] != policy.fingerprint(launch29.read(launch30.REGISTRATION))
        or prior["routes"] != plan["models"]
    ):
        raise ValueError("诊断配置变化")
    cases = scenes32.cases(plan)
    if (
        policy.fingerprint(cases)
        != "c1a022f4bf9f87dd123c98110335f522d850719cb0df03c126cecf9f369097c2"
    ):
        raise ValueError("独立场景变化")
    cases += with_history(cases)
    jobs = [
        list(job) for job in product(probe31.LABELS, range(len(cases)), METHODS, ORDERS)
    ]
    random.Random(321219).shuffle(jobs)
    return dict(
        prior,
        stage="probe32b",
        limit=round(probe32.LIMIT - fee, 10),
        cases=cases,
        jobs=jobs,
        previous={"count": n, "cost": fee, "manifest": policy.fingerprint(prior)},
        source={
            k: policy.fingerprint(
                (probe32.ROOT / "town" / (k + ".py")).read_text("utf8")
            )
            for k in (
                "probe31",
                "probe32",
                "probe32b",
                "scenes32",
                "menu32",
                "identity32",
                "choice31",
                "plain31",
            )
        },
        criteria="独立自由题12个，对比首项率和倒序相对同序的行动一致性下降，单列各模型。保护指标为可执行率和独立8题实际完成率，延续每模型每顺序至少7/8标准。仅计各阶段首答。额外配对展示旧信及对发件人的信任，只描述选择，无预期写信率。两组第二步均显示实际行动后果。",
    )


def evaluate(case, job, fetch):
    _, _, method, arm = job
    view = probe31.prepare_view(case, method, arm)
    menu = plain31.prepare(choice31.build(view.messages, view.mapping))
    reverse = arm == "actions"
    render = menu32.action_prompt if method == "rows" else plain31.action_prompt
    raw = fetch(probe31.key_for(job, "action"), render(menu, reverse))
    row = {
        "task": case["task"],
        "selected": "",
        "first": 0,
        "valid": 0,
        "reason": "",
        "answer": None,
    }
    try:
        action, personal = choice31.action_result(menu, raw)
        row["selected"] = action
        row["first"] = int(
            menu["titles"][action] == plain31.items(menu, reverse)[0]["行动"]
        )
        second = None
        if action not in choice31.SINGLE:
            second = fetch(
                probe31.key_for(job, "target"), menu32.target_prompt(menu, action)
            )
        result = choice31.assemble(
            menu, action, personal, second, plain=True, checked=True
        )
        if result.get("message"):
            identity32.check_message(choice31.parse(second)["to"], result["message"])
        allowed = json.loads(view.messages[1]["content"])["可选顶层字段及合法值"]
        normalized = launch28.normalize(
            view, policy.encode(result), view.mapping.values(), allowed
        )
        row["answer"] = json.loads(view.decode(normalized))
        row["valid"] = 1
    except ValueError as exc:
        row["reason"] = str(exc)
    return row["answer"], row


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    spec = specification(plan)
    print(policy.fingerprint(spec), len(spec["jobs"]), spec["limit"], flush=True)
    if args.live:
        probe31.run(plan, spec, FOLDER, evaluate)
