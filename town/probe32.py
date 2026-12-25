"""Paired repeat-list ablation. Reuse the 12 free scenes, never the study process."""

import argparse
import csv
import json
import random
from collections import Counter
from itertools import product

from . import (
    admit21,
    choice31,
    launch28,
    launch29,
    launch30,
    plain31,
    policy,
    probe31,
    probe31c,
    report31,
    routes16,
    social30,
)

ROOT = probe31.ROOT
FOLDER = ROOT / "runs/probe32"
OUT = ROOT / "output/probe32"
METHODS = ("single", "singleList", "split", "splitList")
ORDERS = ("normal", "actions")
LIMIT = 3.0


def specification(plan):
    base = launch29.read(probe31c.FOLDER / "manifest.json")
    if (
        policy.fingerprint(base)
        != "e04a59497cf23530d92a69ad249c5a45914a775b71375213a6ad5ee2e189817a"
    ):
        raise ValueError("自由题来源有变化")
    if base["routes"] != plan["models"] or base["labels"] != probe31.LABELS:
        raise ValueError("模型不同")
    jobs = [list(j) for j in product(probe31.LABELS, range(12), METHODS, ORDERS)]
    random.Random(321218).shuffle(jobs)
    return {
        "stage": "probe32",
        "limit": LIMIT,
        "jobs": jobs,
        "parent": policy.fingerprint(launch29.read(launch30.REGISTRATION)),
        "source": {
            k: policy.fingerprint((ROOT / "town" / (k + ".py")).read_text("utf8"))
            for k in ("choice31", "plain31", "probe31", "probe32")
        },
        "cases": base["cases"],
        "labels": probe31.LABELS,
        "routes": plan["models"],
        "exchange": plan["exchange_assumption"],
        "endpoints": {s: v[0] for s, v in routes16.SERVICES.items()},
        "criteria": "同一场景、模型、顺序配对。主要比较明确选择写信的比例，次要比较定向行动、首项和可识别率。各自比较有无重复列举通信选项，不跨版推断单因素。按居民聚合两种顺序及五个模型，配对差值描述。只测初选，不结算。",
    }


def render(case, method, arm):
    reverse = arm == "actions"
    if method.startswith("single"):
        view = probe31.prepare_view(case, "one", arm)
        messages = view.messages
        obs = json.loads(case["messages"][1]["content"])
        codes = [
            x["编号"]
            for x in obs["选项"]
            if case["mapping"][x["编号"]] in social30.DIRECT
        ]
        fragment = "编号 " + "、".join(codes) + " 必须另填to"
        if messages[0]["content"].count(fragment) != 1:
            raise ValueError("无法还原定向选项")
        if method == "single":
            messages[0]["content"] = messages[0]["content"].replace(
                fragment, "标明须填to的行动必须另填to"
            )
        return messages
    menu = choice31.build(case["messages"], case["mapping"])
    messages = plain31.action_prompt(menu, reverse)
    if method == "splitList":
        labels = set(choice31.DIRECT.values())
        names = [x["行动"] for x in plain31.items(menu, reverse) if x["行动"] in labels]
        messages[0]["content"] += "定向行动包括" + "、".join(names) + "。"
    return messages


def evaluate(case, job, fetch):
    _, _, method, arm = job
    messages = render(case, method, arm)
    raw = fetch(probe31.key_for(job, "action"), messages)
    selected = ""
    first = False
    valid = False
    try:
        if method.startswith("single"):
            view = probe31.prepare_view(case, "one", arm)
            options = json.loads(messages[1]["content"])
            code = choice31.parse(raw).get("pick")
            if isinstance(code, str) and code in view.mapping:
                selected = choice31.family(view.mapping[code])
                first = code == options["选项"][0]["编号"]
                launch28.normalize(
                    view, raw, view.mapping.values(), options["可选顶层字段及合法值"]
                )
                valid = True
        else:
            menu = choice31.build(case["messages"], case["mapping"])
            selected, _ = choice31.action_result(menu, raw)
            first = (
                menu["titles"][selected]
                == plain31.items(menu, arm == "actions")[0]["行动"]
            )
            valid = True
    except ValueError:
        pass
    return selected or None, {
        "action": selected,
        "direct": int(selected in social30.DIRECT),
        "mail": int(selected == "mail"),
        "recognized": int(bool(selected)),
        "first": int(first),
        "valid": int(valid),
    }


def reconstruct(spec, records, evaluator):
    seen = set()
    rows = []
    for job in spec["jobs"]:
        model, i, method, arm = job
        case = spec["cases"][i]
        route = dict(spec["routes"][spec["labels"].index(model)], max_tokens=None)

        def fetch(key, messages, route=route):
            name, digest, call = records[key]
            if name != route["model"] or digest != policy.fingerprint(
                routes16.payload(route, messages)
            ):
                raise ValueError("请求无法重建 " + key)
            if key in seen:
                raise ValueError("重复计数 " + key)
            seen.add(key)
            return (
                None
                if call.get("finish") == "length" or call.get("refusal")
                else call.get("raw")
            )

        _, result = evaluator(case, job, fetch)
        rows.append(
            {
                "model": model,
                "case": i,
                "day": case["day"],
                "actor": case["person"],
                "method": method,
                "arm": arm,
                **result,
            }
        )
    if seen != records.keys():
        raise ValueError("存在未核对的请求")
    return rows


def save(name, rows, summary):
    OUT.mkdir(exist_ok=True)
    with (OUT / (name + ".csv")).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, list(dict.fromkeys(k for row in rows for k in row)))
        writer.writeheader()
        writer.writerows(rows)
    (OUT / (name + ".json")).write_bytes(
        json.dumps(summary, ensure_ascii=False, indent=2).encode()
    )


def paired(rows, left, right, metric):
    table = {(x["method"], x["model"], x["case"], x["arm"]): x[metric] for x in rows}
    diff = []
    for i in range(12):
        values = [
            table[right, m, i, arm] - table[left, m, i, arm]
            for m in probe31.LABELS
            for arm in ORDERS
        ]
        diff.append(sum(values) / len(values))
    rng = random.Random(3201)
    boots = sorted(sum(rng.choices(diff, k=12)) / 12 for _ in range(10000))
    return {
        "差值": sum(diff) / 12,
        "居民重抽范围": [boots[249], boots[9749]],
        "增加人数": sum(x > 0 for x in diff),
        "减少人数": sum(x < 0 for x in diff),
    }


def report():
    spec, records, n, cost = report31.read(FOLDER)
    rows = reconstruct(spec, records, evaluate)
    summary = {"count": n, "cost": cost, "manifest": policy.fingerprint(spec)}
    for method in METHODS:
        group = [x for x in rows if x["method"] == method]
        counts = {
            k: sum(x[k] for x in group)
            for k in ("mail", "direct", "recognized", "valid", "first")
        }
        summary[method] = {
            **counts,
            "n": len(group),
            "写信按模型": [
                sum(x["mail"] for x in group if x["model"] == m) for m in probe31.LABELS
            ],
            "行动": Counter(x["action"] for x in group),
        }
        if method in ("single", "split"):
            summary[method + "配对"] = {
                k: paired(rows, method, method + "List", k) for k in ("mail", "direct")
            }
    save("lists", rows, summary)
    print(summary)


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
        print(policy.fingerprint(spec), len(spec["jobs"]), flush=True)
        if args.live:
            probe31.run(plan, spec, FOLDER, evaluate)
