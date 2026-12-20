"""Descriptive matched outcomes. Never impute an action for an invalid first answer."""

import json
from collections import Counter, defaultdict
from statistics import mean, median

from .. import launch29, launch40, policy
from . import low, scenarios, study

CONTRASTS = {
    "增加三餐存粮": ("empty", "stock"),
    "余额18时增加三餐存粮": ("tight", "stockTight"),
    "空柜时减少现金": ("empty", "tight"),
    "有存粮时减少现金": ("stock", "stockTight"),
    "空柜时今天没吃且饱腹低": ("empty", "hungry"),
}


def verified(folder, output):
    proof = launch29.read(folder / "verified.json")
    data = launch29.read(output / "results.json")
    if (policy.fingerprint(data) != proof["results"] or len(data) != proof["count"]
            or launch40.database_hash(folder) != proof["database"]
            or policy.fingerprint(launch29.read(folder / "manifest.json")) != proof["manifest"]):
        raise ValueError("结果摘要或账本有变化")
    return data, proof


def quantity(value):
    if value == "pass":
        return 0
    return int(value)


def contrast(pairs, field="pick", food=False):
    # Include pass and explicit 不指定 as real choices, never count missing
    # leisure, format errors or truncations as an intentional opt-out.
    complete = [
        (a, b) for a, b in pairs
        if a["valid"] and b["valid"] and a[field] is not None and b[field] is not None
    ]
    if any(a["actor"] != b["actor"] for a, b in pairs):
        raise ValueError("错配居民")
    result = {
        "题对": len(pairs), "均有效且有明确选择": len(complete),
        "选项变化": sum(a[field] != b[field] for a, b in complete),
    }
    if food:
        deltas = [(a["actor"], quantity(a[field]), quantity(b[field])) for a, b in complete]
        result.update(
            加量=sum(x < y for _, x, y in deltas),
            减量=sum(x > y for _, x, y in deltas),
            改变是否补货=sum(bool(x) != bool(y) for _, x, y in deltas),
            有效居民=len({i for i, _, _ in deltas}),
            有数量变化的居民=len({i for i, x, y in deltas if x != y}),
            份数净变化=sum(y - x for _, x, y in deltas),
        )
    return result


def matched_reversal(profiles, field):
    work = field == "pick"
    order = "workReverse" if work else "leisureReverse"
    first = "firstWork" if work else "firstLeisure"
    matched = []
    for group in profiles:
        triple = tuple(group["work", key] for key in ("base", "repeat", order))
        if all(row["valid"] and row[field] is not None for row in triple):
            matched.append(triple)
    return {
        "三题均明确有效": len(matched),
        "原题重问改选": sum(a[field] != b[field] for a, b, _ in matched),
        "倒序改选": sum(a[field] != c[field] for a, _, c in matched),
        "仅倒序时改选": sum(a[field] == b[field] != c[field] for a, b, c in matched),
        "仅重问时改选": sum(a[field] == c[field] != b[field] for a, b, c in matched),
        "倒序前后都选第一项": sum(a[field] == a[first] and c[field] == c[first]
                                     for a, _, c in matched),
    }


def summarize(rows):
    index = defaultdict(dict)
    for row in rows:
        key = (row["state"], row["order"])
        if key in index[row["actor"]]:
            raise ValueError("题目重复")
        index[row["actor"]][key] = row
    if any(len(group) != 15 for group in index.values()):
        raise ValueError("某位居民的对照条件不全")
    profiles = list(index.values())
    work = [x for x in rows if x["slot"] == "work"]
    market = [x for x in rows if x["slot"] == "market" and x["order"] != "repeat"]
    valid_food = [x for x in market if x["valid"]]
    evidence = [x for x in rows if x["observed"]]
    reported = [x["reasoning"] for x in rows if x["reasoning"] is not None]
    metrics = {
        "人数": len(index), "提问": len(rows), "合法": sum(x["valid"] for x in rows),
        "截断": sum(x["truncated"] for x in rows),
        "观察到推理": len(evidence), "有推理计数": len(reported),
        "推理计数中位数": median(reported) if reported else None,
        "含重试总费用": round(sum(x["cost"] for x in rows), 10),
        "请求耗时秒中位数": round(median(x["elapsed"] for x in rows), 3),
        "输出均值": round(mean(x["output"] for x in rows), 2),
        "工作有效": sum(x["valid"] for x in work), "工作题数": len(work),
        "晚市有效不含重复": len(valid_food), "晚市题数不含重复": len(market),
        "晚市选择不含重复": Counter(x["pick"] for x in valid_food),
        "晚市各状态": {}, "同人同序改变处境": {}, "晚市换序": {},
        "工作和休闲": {},
    }
    for name, (left, right) in CONTRASTS.items():
        pairs = [(g[left, order], g[right, order]) for g in profiles for order in ("0", "1")]
        metrics["同人同序改变处境"][name] = contrast(pairs, food=True)
    for state in scenarios.STATES:
        choices = [x["pick"] for x in valid_food if x["state"] == state]
        metrics["晚市各状态"][state] = dict(Counter(choices))
        pairs = [(g[state, "0"], g[state, "1"]) for g in profiles]
        metrics["晚市换序"][state] = contrast(pairs, food=True)
    metrics["晚市换序"]["合计"] = contrast([
        (g[state, "0"], g[state, "1"]) for g in profiles for state in scenarios.STATES
    ], food=True)
    repeat = []
    for g in profiles:
        again = g["empty", "repeat"]
        repeat.append((g["empty", again["firstFood"]], again))
    metrics["晚市原样重问"] = contrast(repeat, food=True)
    for order in ("repeat", "workReverse", "leisureReverse"):
        pairs = [(g["work", "base"], g["work", order]) for g in profiles]
        metrics["工作和休闲"][order] = {
            "主行动": contrast(pairs), "休闲": contrast(pairs, "leisure"),
        }
    for field, first in (("pick", "firstWork"), ("leisure", "firstLeisure")):
        explicit = [x for x in work if x["valid"] and x[field] is not None]
        metrics["工作和休闲"][field] = {
            "明确选择": len(explicit), "选择首项": sum(x[field] == x[first] for x in explicit),
            "分布": Counter(x[field] for x in explicit),
            "三题交集": matched_reversal(profiles, field),
        }
    return metrics


def same_questions(direct, treatment):
    def identity(row):
        return row["actor"], row["slot"], row["state"], row["order"]

    control = {identity(row): row for row in direct}
    pairs = [(control[identity(row)], row) for row in treatment]
    if len(pairs) != len(control) or len({identity(row) for row in treatment}) != len(control):
        raise ValueError("不同推理档题目不配对")
    market = [(a, b) for a, b in pairs if a["slot"] == "market" and a["order"] != "repeat"]
    work = [(a, b) for a, b in pairs if a["slot"] == "work" and a["order"] != "repeat"]
    return {
        "两次都有效": sum(a["valid"] and b["valid"] for a, b in pairs),
        "仅直接回答有效": sum(a["valid"] and not b["valid"] for a, b in pairs),
        "仅开启推理有效": sum(not a["valid"] and b["valid"] for a, b in pairs),
        "两次都无效": sum(not a["valid"] and not b["valid"] for a, b in pairs),
        "购粮变化不含重复": contrast(market, food=True),
        "工作变化不含重复": contrast(work),
        "休闲变化不含重复": contrast(work, field="leisure"),
    }


def main():
    rows, proof = verified(study.FOLDER, study.OUTPUT)
    groups = defaultdict(list)
    for row in rows:
        label = row["model"] + (" 默认推理" if row["thinking"] else " 直接")
        groups[label].append(row)
    summary = {"主测": proof, "组别": {k: summarize(groups[k]) for k in sorted(groups)}}
    direct = [s for label, s in summary["组别"].items() if label.endswith(" 直接")]
    summary["五模型直接回答合计"] = {
        field: sum((Counter(s["工作和休闲"][field]["三题交集"]) for s in direct), Counter())
        for field in ("pick", "leisure")
    }
    summary["同题切档"] = {
        model: same_questions(groups[model + " 直接"], groups[model + " 默认推理"])
        for model in ("Granite", "Qwen3")
    }
    if (low.FOLDER / "verified.json").exists():
        followup, check = verified(low.FOLDER, low.OUTPUT)
        manifest = launch29.read(low.FOLDER / "manifest.json")
        if (manifest["previousDatabase"] != proof["database"]
                or set(x["actor"] for x in followup) != set(low.ACTORS)
                or proof["cost"] + check["cost"] > study.CAP):
            raise ValueError("追加复测与主测不符")
        matched = {"低推理": summarize(followup)}
        for mode in ("直接", "默认推理"):
            cohort = [r for r in groups["Granite " + mode] if r["actor"] in low.ACTORS]
            matched[mode] = summarize(cohort)
            if mode == "直接":
                summary["同题切档"]["Granite低推理"] = same_questions(cohort, followup)
        summary.update(低档复测=check, Granite同题=matched)
    output = study.OUTPUT / "同题诊断数据.json"
    output.write_text(json.dumps(summary, ensure_ascii=False, indent=2), "utf8")
    print(output)


if __name__ == "__main__":
    main()
