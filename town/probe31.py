"""Order sensitivity and explicit-intent probes. No live dispatch by default."""

import argparse
import json
import random
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy

from . import (
    admit21,
    behavior30,
    choice31,
    cognition17,
    launch21,
    launch28,
    launch29,
    launch30,
    meter21,
    policy,
    routes16,
)

ROOT = launch21.ROOT
FOLDER = ROOT / "runs/probe31"
LIMIT = 3.0
LABELS = behavior30.LABELS
SEED = 311218
PROTOCOLS = ("one", "split")
ARMS = ("normal", "repeat", "actions", "targets")
NEW = (
    ("pledgeMeal", "我想正式承诺明日晚市后送给对方一餐，不赠钱。"),
    ("preserve", "我想发起果酱教学合作邀请，请对方共同出资举办。"),
    ("askWork", "我在找工作，想请对方帮我介绍岗位，不是我要招聘。"),
    ("pledgeCash", "我愿意正式承诺明日晚市后给对方五币，不送餐。"),
)


def cases():
    old = launch29.read(ROOT / "runs/behavior30b/manifest.json")
    if (
        policy.fingerprint(old)
        != "357838295b501df739aabebd03cdb2183948cb0e17d7999b851e737fc11131d4"
    ):
        raise ValueError("原始诊断变更")
    result = []
    for arm in ("known", "new", "free"):
        for j, c in enumerate(old["cases"][24:]):
            row = {k: c[k] for k in ("person", "day", "slot", "mapping")}
            messages = deepcopy(c["B" if arm == "known" else "A"])
            target, recipient = c["target"], c["recipient"]
            if arm == "new":
                obs = json.loads(messages[1]["content"])
                target, task = NEW[j]
                recipient = obs["可选顶层字段及合法值"]["to"][[15, 37, 63, 81][j]]
                obs["本人本次意愿"] = "对方是" + recipient + "。" + task
                messages[1]["content"] = policy.encode(obs)
            elif arm == "free":
                target, recipient = "", ""
            row.update(messages=messages, task=arm, target=target, recipient=recipient)
            result.append(row)
    return result


def spec_for(plan):
    original = launch29.read(ROOT / "plan/formal30.json")
    if original["models"] != plan["models"]:
        raise ValueError("模型变化")
    jobs = [
        (m, i, method, arm)
        for m in LABELS
        for i in range(12)
        for method in PROTOCOLS
        for arm in (*ARMS, *(("targetRepeat",) if method == "split" else ()))
    ]
    random.Random(SEED).shuffle(jobs)
    return {
        "stage": "probe31",
        "limit": LIMIT,
        "parent": policy.fingerprint(original),
        "source": {
            name: policy.fingerprint((ROOT / "town" / (name + ".py")).read_text("utf8"))
            for name in ("probe31", "choice31")
        },
        "labels": LABELS,
        "routes": plan["models"],
        "exchange": plan["exchange_assumption"],
        "endpoints": {s: v[0] for s, v in routes16.SERVICES.items()},
        "cases": cases(),
        "jobs": [list(job) for job in jobs],
        "criteria": "8个指定任务每模型至少7项正确。原序、同序重复及倒序均需达标。4个自由场景无标准答案。无效首答计失败。不得把目标写入解码。",
    }


def prepare_view(c, method, arm):
    messages = deepcopy(c["messages"])
    if method == "one" and arm in ("actions", "targets"):
        obs = json.loads(messages[1]["content"])
        if arm == "actions":
            obs["选项"].reverse()
        else:
            obs["可选顶层字段及合法值"]["to"].reverse()
        messages[1]["content"] = policy.encode(obs)
    return cognition17.Presentation(messages, c["mapping"], None, policy.UNLIMITED)


def key_for(job, phase):
    model, i, method, arm = job
    if phase == "action" and arm in ("targets", "targetRepeat"):
        arm = "normal"
    return f"{model}/{i}/social/{method}/{arm}/{phase}"


def evaluate(case, job, fetch):
    _, _, method, arm = job
    view = prepare_view(case, method, arm)
    if method == "one":
        raw = fetch(key_for(job, "one"), view.messages)
        try:
            fields = json.loads(view.messages[1]["content"])["可选顶层字段及合法值"]
            raw = launch28.normalize(view, raw, view.mapping.values(), fields)
        except ValueError:
            return None, [{"phase": "one", "raw": raw, "error": "invalid"}]
        return json.loads(view.decode(raw)), [{"phase": "one", "raw": raw}]

    def send(phase, n, messages):
        return fetch(key_for(job, phase), messages)

    raw, trace = choice31.decide(
        view,
        send,
        flip_actions=arm == "actions",
        flip_targets=arm == "targets",
        plain=method == "plain",
    )
    return (json.loads(view.decode(raw)) if raw else None), trace


def run(plan, spec, folder=FOLDER, evaluate_job=evaluate):
    if (
        not (launch29.FOLDER / "PAUSE").exists()
        or launch30.FOLDER.exists()
        or (ROOT / "runs/formal31").exists()
    ):
        raise ValueError("正式实验须暂停")
    with launch21.exclusive(folder):
        path = folder / "manifest.json"
        if path.exists():
            if launch29.read(path) != spec:
                raise ValueError("禁止跨版本重发诊断")
        else:
            _, balance = launch30.check(plan)
            if balance < LIMIT:
                raise ValueError("累计预算不足")
            path.write_bytes(policy.encode(spec).encode())
        keys = routes16.credentials({r["service"] for r in plan["models"]})
        models = {
            name: r["model"] for name, r in zip(LABELS, plan["models"], strict=True)
        }

        def submit(route, body):
            return routes16.submit(route, body, keys[route["service"]])

        journal = meter21.Journal(folder / "study.sqlite", spec)
        with closing(journal.db):
            meter = launch28.ReliableMeter(journal, plan, spec["limit"], submit)

            def task(job):
                def send(key, messages):
                    if (folder / "PAUSE").exists():
                        raise ValueError("诊断暂停")
                    return meter(key, models[job[0]], messages)

                return evaluate_job(spec["cases"][job[1]], job, send)[0] is not None

            # For each subject the three target-list comparisons share exactly
            # one initial choice. Serialize those jobs to avoid duplicate calls.
            groups = {}
            for job in spec["jobs"]:
                m, i, method, arm = job
                block = (
                    "fixed"
                    if method != "one" and arm in ("normal", "targets", "targetRepeat")
                    else arm
                )
                groups.setdefault((m, i, method, block), []).append(job)

            def group(jobs):
                return [task(job) for job in jobs]

            with ThreadPoolExecutor(10) as pool:
                total = valid = 0
                for batch in pool.map(group, groups.values()):
                    total += len(batch)
                    valid += sum(batch)
                    if total % 20 < len(batch):
                        print(total, valid, flush=True)
            print(
                journal.db.execute(
                    "SELECT count(*),count(reply),sum(fee) FROM calls"
                ).fetchone()
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    spec = spec_for(plan)
    print(policy.fingerprint(spec), len(spec["jobs"]), flush=True)
    if args.live:
        run(plan, spec)
