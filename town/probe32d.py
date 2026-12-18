"""One-clause opt-out contrast plus a separately scored, example-free target form."""

import argparse
import random

from . import (
    admit21,
    choice31,
    label32,
    launch29,
    launch30,
    menu32,
    neutral32,
    plain31,
    policy,
    probe31,
    probe32,
    probe32b,
    probe32c,
    report31,
    report32,
)

FOLDER = probe32.ROOT / "runs/probe32d"


def specification(plan):
    last, _, count, cost = report31.read(probe32c.FOLDER)
    base = launch29.read(probe32b.FOLDER / "manifest.json")
    if (
        last["parent"] != policy.fingerprint(launch29.read(launch30.REGISTRATION))
        or plan["models"] != base["routes"]
    ):
        raise ValueError("配置变化")
    jobs = []
    for m, i, method, arm in base["jobs"]:
        if method != "rows":
            continue
        jobs.append([m, i, "neutral", arm])
        if base["cases"][i]["task"] == "free":
            jobs.append([m, i, "kept", arm])
    random.Random(321220).shuffle(jobs)
    return dict(
        base,
        stage="probe32d",
        limit=round(last["limit"] - cost, 10),
        jobs=jobs,
        previous={"count": count, "cost": cost, "manifest": policy.fingerprint(last)},
        source={
            k: policy.fingerprint(
                (probe32.ROOT / "town" / (k + ".py")).read_text("utf8")
            )
            for k in (
                "choice31",
                "plain31",
                "probe31",
                "menu32",
                "identity32",
                "label32",
                "neutral32",
                "probe32",
                "probe32b",
                "probe32d",
            )
        },
        criteria="同批自由场景同时重测初选，两组仅差不参与说明中的保留已有关系与承诺。主指标不参与比例。删句版另做完整第二步，不给示例正文，保留完整姓名编号核验。使用原题做探索，不能作为新留出验证。",
    )


def evaluate(case, job, fetch):
    _, _, method, arm = job
    menu = plain31.prepare(choice31.build(case["messages"], case["mapping"]))
    reverse = arm == "actions"
    original = menu32.action_prompt(menu, reverse)
    edited = neutral32.action_prompt(menu, reverse)
    fragment = "【本次不参与】本次不发起社交行动，保留已有关系与承诺"
    if (
        original[1]["content"].count(fragment) != 1
        or original[0] != edited[0]
        or original[1]["content"].replace(fragment, fragment.split("，")[0])
        != edited[1]["content"]
    ):
        raise ValueError("初选输入不止一处变化")
    if method == "kept":
        raw = fetch(probe31.key_for(job, "action"), original)
        try:
            key, _ = choice31.action_result(menu, label32.normalize(menu, raw))
            return key, {"selected": key, "task": "free"}
        except ValueError:
            return None, {"selected": "", "task": "free"}

    selected = None

    def send(key, messages):
        nonlocal selected
        if key.endswith("/action"):
            raw = fetch(key, edited)
            try:
                normalized = label32.normalize(menu, raw)
                selected, _ = choice31.action_result(menu, normalized)
                return normalized
            except ValueError:
                return raw
        return fetch(key, neutral32.target_prompt(menu, selected))

    return probe32b.evaluate(case, job, send)


def report():
    spec, records, n, cost = report31.read(FOLDER)
    if cost > spec["limit"]:
        raise ValueError("诊断费用超出预留")
    rows = probe32.reconstruct(spec, records, evaluate)
    primary = {}
    for method in ("neutral", "kept"):
        group = [x for x in rows if x["task"] == "free" and x["method"] == method]
        primary[method] = {
            "跳过": sum(r["selected"] == "pass" for r in group),
            "有效": sum(bool(r["selected"]) for r in group),
            "各模型": [
                sum(r["selected"] == "pass" for r in group if r["model"] == m)
                for m in probe31.LABELS
            ],
        }
    full = [x for x in rows if x["method"] == "neutral"]
    report32.score(spec["cases"], full)
    summary = report32.by_group(full, spec["cases"])
    summary.update(
        {
            "count": n,
            "cost": cost,
            "manifest": policy.fingerprint(spec),
            "初选": primary,
        }
    )
    print(summary)
    models = {}
    for m in probe31.LABELS:
        sub = report32.by_group([x for x in full if x["model"] == m], spec["cases"])
        print(m, sub["自由首项"], sub["自由行动一致"], sub["指定按顺序"])
        models[m] = sub
    summary["各模型"] = models
    summary["全部通过"] = all(min(v["指定按顺序"]) >= 7 for v in models.values())
    probe32.save("neutral", rows, summary)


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
