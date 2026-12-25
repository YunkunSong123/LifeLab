"""Complete only missing target phases after exact printed-label recognition."""

import argparse
from copy import deepcopy

from . import (
    admit21,
    choice31,
    label32,
    launch29,
    launch30,
    policy,
    probe31,
    probe32,
    probe32b,
    report31,
    report32,
)

FOLDER = probe32.ROOT / "runs/probe32c"


def specification(plan, *, historical=False):
    parent = (
        probe32.FOLDER / "formal30-before.json" if historical else launch30.REGISTRATION
    )
    source = FOLDER if historical else probe32.ROOT / "town"
    base, records, n, fee = report31.read(probe32b.FOLDER)
    if (
        base["parent"] != policy.fingerprint(launch29.read(parent))
        or plan["models"] != base["routes"]
    ):
        raise ValueError("候选或路由已变化")
    rows = probe32.reconstruct(base, records, probe32b.evaluate)
    jobs = []
    cases = deepcopy(base["cases"])
    for job, row in zip(base["jobs"], rows, strict=True):
        if row["method"] != "rows" or row["selected"]:
            continue
        case = cases[row["case"]]
        menu = choice31.build(case["messages"], case["mapping"])
        key = probe31.key_for(job, "action")
        original = records[key][2]
        if original.get("refusal") or original.get("finish") == "length":
            continue
        raw = original.get("raw")
        try:
            normalized = label32.normalize(menu, raw)
            if normalized == raw:
                continue
            choice31.action_result(menu, normalized)
        except ValueError:
            continue
        if probe31.key_for(job, "target") in records:
            raise ValueError("原记录已有对象，禁止重复提问")
        case.setdefault("printed", {})[key] = raw
        jobs.append(job)
    return dict(
        base,
        stage="probe32c",
        cases=cases,
        jobs=jobs,
        limit=round(base["limit"] - fee, 10),
        previous={"count": n, "cost": fee, "manifest": policy.fingerprint(base)},
        source={
            **base["source"],
            **{
                name: policy.fingerprint((source / (name + ".py")).read_text("utf8"))
                for name in ("label32", "probe32c")
            },
        },
        criteria="仅补原始 action 完整复制【行动名称】且其余字段均有效的第二步。不重新抽取行动或替人选对象。单列补后与严格首答。",
    )


def evaluate(case, job, fetch):
    action_key = probe31.key_for(job, "action")
    menu = choice31.build(case["messages"], case["mapping"])

    def resume(key, messages):
        if key == action_key:
            return label32.normalize(menu, case["printed"][key])
        return fetch(key, messages)

    return probe32b.evaluate(case, job, resume)


def report():
    spec, records, n, fee = report31.read(FOLDER)
    if spec != specification(admit21.plan21(), historical=True) or fee > spec["limit"]:
        raise ValueError("补测输入或费用变更")
    patched = probe32.reconstruct(spec, records, evaluate)
    base, originals, _, _ = report31.read(probe32b.FOLDER)
    initial = probe32.reconstruct(base, originals, probe32b.evaluate)
    updates = {tuple(job): row for job, row in zip(spec["jobs"], patched, strict=True)}
    combined = []
    for job, row in zip(base["jobs"], initial, strict=True):
        if row["method"] == "rows":
            replacement = updates.get(tuple(job))
            final = replacement or row
            final["printedLabel"] = int(replacement is not None)
            combined.append(final)
    report32.score(base["cases"], combined)
    summary = report32.by_group(combined, base["cases"])
    summary.update(
        {
            "count": n,
            "cost": fee,
            "manifest": policy.fingerprint(spec),
            "补答组数": len(patched),
            "补后有效": sum(x["valid"] for x in patched),
        }
    )
    print(summary)
    models = {}
    for m in probe31.LABELS:
        sub = report32.by_group([x for x in combined if x["model"] == m], base["cases"])
        print(m, sub["自由首项"], sub["自由行动一致"], sub["指定按顺序"])
        models[m] = sub
    summary["各模型"] = models
    summary["全部通过"] = all(min(v["指定按顺序"]) >= 7 for v in models.values())
    probe32.save("labels", combined, summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    opt = parser.add_mutually_exclusive_group()
    opt.add_argument("--live", action="store_true")
    opt.add_argument("--report", action="store_true")
    args = parser.parse_args()
    if args.report:
        report()
    else:
        plan = admit21.plan21()
        spec = specification(plan)
        print(policy.fingerprint(spec), len(spec["jobs"]), spec["limit"], flush=True)
        if args.live:
            probe31.run(plan, spec, FOLDER, evaluate)
