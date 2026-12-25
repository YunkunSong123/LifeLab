"""Randomize only first-stage directory visibility on the held-out free scenes."""

import argparse
import csv
import json
import random
from collections import Counter

from . import (
    admit21,
    choice31,
    plain31,
    policy,
    probe31,
    probe31c,
    report31,
    routes16,
    social30,
)

FOLDER = probe31.ROOT / "runs/probe31d"
METHODS = ("hidden", "directory")


def spec_for(plan):
    base, replies, n, fee = report31.read(probe31c.FOLDER)
    report31.reconstruct(base, replies)
    if base["routes"] != plan["models"] or base["stage"] != "probe31c":
        raise ValueError("自由选择对照条件变化")
    jobs = [
        [m, i, method, arm]
        for m, i, old, arm in base["jobs"]
        if old == "plain"
        for method in METHODS
    ]
    random.Random(311221).shuffle(jobs)
    return dict(
        base,
        stage="probe31d",
        source={
            s: policy.fingerprint(
                (probe31.ROOT / "town" / (s + ".py")).read_text("utf8")
            )
            for s in ("choice31", "plain31", "probe31", "probe31d")
        },
        limit=round(base["limit"] - fee, 10),
        prior={
            **base["prior"],
            "probe31c": {"calls": n, "fee": fee, "manifest": policy.fingerprint(base)},
        },
        jobs=jobs,
        criteria="只比较首次选中的行动类型。两组可见内容只有第一步有无通讯录不同。以写信和全部定向行动占全部请求比例作描述，不选择收件人，不结算。",
    )


def evaluate(case, job, fetch):
    _, _, method, arm = job
    menu = choice31.build(case["messages"], case["mapping"])
    if method == "directory":
        menu["obs"]["可联系居民"] = list(menu["groups"]["mail"])
    prompt = plain31.action_prompt(menu, arm == "actions")
    raw = fetch(probe31.key_for(job, "action"), prompt)
    try:
        return choice31.action_result(menu, raw)[0], raw
    except ValueError:
        return None, raw


def report():
    spec, replies, n, fee = report31.read(FOLDER)
    base, control, _, _ = report31.read(probe31c.FOLDER)
    if base["cases"] != spec["cases"] or fee > spec["limit"]:
        raise ValueError("对照场景或费用不一致")
    rows = []
    prompts = {}
    seen = set()
    for job in spec["jobs"]:
        m, i, method, arm = job
        route = dict(spec["routes"][spec["labels"].index(m)], max_tokens=None)

        def fetch(key, prompt, m=m, i=i, method=method, arm=arm, route=route):
            model, digest, call = replies[key]
            if model != route["model"] or digest != policy.fingerprint(
                routes16.payload(route, prompt)
            ):
                raise ValueError("复核请求不符")
            if (
                method == "hidden"
                and digest != control[f"{m}/{i}/social/plain/{arm}/action"][1]
            ):
                raise ValueError("原始组输入发生变化")
            prompts[m, i, arm, method] = prompt
            seen.add(key)
            return (
                None
                if call.get("finish") == "length" or call.get("refusal")
                else call.get("raw")
            )

        action, raw = evaluate(spec["cases"][i], job, fetch)
        rows.append(
            {
                "model": m,
                "case": i,
                "method": method,
                "arm": arm,
                "selected": action or "",
                "raw": raw,
            }
        )
    if seen != replies.keys():
        raise ValueError("请求记录不完整")
    for (m, i, arm, method), prompt in prompts.items():
        if method == "directory":
            menu = choice31.build(
                spec["cases"][i]["messages"], spec["cases"][i]["mapping"]
            )
            line = "\n可联系居民 " + policy.encode(list(menu["groups"]["mail"]))
            original = prompts[m, i, arm, "hidden"]
            if (
                prompt[0] != original[0]
                or prompt[1]["content"].count(line) != 1
                or prompt[1]["content"].replace(line, "") != original[1]["content"]
            ):
                raise ValueError("名单外还有其他变化")
    summary = {"manifest": policy.fingerprint(spec), "count": n, "cost": fee}
    for method in METHODS:
        group = [x for x in rows if x["method"] == method]
        summary[method] = {
            "回答数": len(group),
            "有效": sum(bool(x["selected"]) for x in group),
            "定向": sum(x["selected"] in social30.DIRECT for x in group),
            "写信按模型": [
                sum(x["model"] == m and x["selected"] == "mail" for x in group)
                for m in probe31.LABELS
            ],
            "行动": Counter(x["selected"] or "无效" for x in group),
        }
    with (report31.OUT / "directory.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as f:
        writer = csv.DictWriter(f, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (report31.OUT / "directory.json").write_bytes(
        json.dumps(summary, ensure_ascii=False, indent=2).encode()
    )
    print(summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--live", action="store_true")
    action.add_argument("--report", action="store_true")
    args = parser.parse_args()
    if args.report:
        report()
    else:
        plan = admit21.plan21()
        spec = spec_for(plan)
        print(policy.fingerprint(spec), len(spec["jobs"]), spec["limit"], flush=True)
        if args.live:
            probe31.run(plan, spec, FOLDER, evaluate)
