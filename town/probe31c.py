"""Check unprompted social choices on other dates, without simulated invitations."""

import argparse
import csv
import json
import random
from collections import Counter

from . import admit21, free31, policy, probe31, report31, social30

FOLDER = probe31.ROOT / "runs/probe31c"
ARMS = ("normal", "repeat", "actions")
METHODS = ("one", "plain")


def spec_for(plan):
    prior = {}
    for folder in (probe31.FOLDER, probe31.ROOT / "runs/probe31b"):
        base, records, count, fee = report31.read(folder)
        report31.reconstruct(base, records)
        prior[folder.name] = {
            "calls": count,
            "fee": fee,
            "manifest": policy.fingerprint(base),
        }
        if base["routes"] != plan["models"] or base["stage"] != folder.name:
            raise ValueError("原诊断模型或账目变更")
    tasks = free31.cases(plan)
    if len(tasks) != 12 or any(
        c["task"] != "free"
        or c["target"]
        or c["recipient"]
        or "本人本次意愿" in c["messages"][1]["content"]
        for c in tasks
    ):
        raise ValueError("自由题混入指定任务")
    jobs = [
        [m, i, method, arm]
        for m in probe31.LABELS
        for i in range(len(tasks))
        for method in METHODS
        for arm in ARMS
    ]
    random.Random(311220).shuffle(jobs)
    return dict(
        base,
        stage="probe31c",
        source={
            name: policy.fingerprint(
                (probe31.ROOT / "town" / (name + ".py")).read_text("utf8")
            )
            for name in ("choice31", "plain31", "probe31", "free31", "probe31c")
        },
        limit=round(probe31.LIMIT - sum(p["fee"] for p in prior.values()), 10),
        prior=prior,
        cases=tasks,
        jobs=jobs,
        criteria="无指定目标，无标准答案。比较全部回答中可执行的定向行动、有效率、类型分布。同序和倒序不作独立样本。",
    )


def report():
    spec, records, count, fee = report31.read(FOLDER)
    if fee > spec["limit"]:
        raise ValueError("超出补测费用")
    rows = report31.reconstruct(spec, records)
    for row in rows:
        row.pop("answer")
        row["day"] = spec["cases"][row["case"]]["day"]
    summary = {"manifest": policy.fingerprint(spec), "count": count, "cost": fee}
    for method in METHODS:
        group = [r for r in rows if r["method"] == method]
        direct = [r for r in group if r["pick"] in social30.DIRECT]
        summary[method] = {
            "有效": sum(r["valid"] for r in group),
            "定向": len(direct),
            "定向按顺序": [sum(r["arm"] == arm for r in direct) for arm in ARMS],
            "定向按模型": [
                sum(r["model"] == m for r in direct) for m in probe31.LABELS
            ],
            "定向按日期": Counter(r["day"] for r in direct),
            "行动": Counter(r["action"] or "无效" for r in group),
        }
    print(summary)
    with (report31.OUT / "free.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (report31.OUT / "free.json").write_bytes(
        json.dumps(summary, ensure_ascii=False, indent=2).encode()
    )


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
            probe31.run(plan, spec, FOLDER)
