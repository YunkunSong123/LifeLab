"""Rescore recorded attempts offline, with no imputation or answer repair."""

import argparse
import json
from pathlib import Path

from .bank15 import GROUPS, LETTERS, SEED, bank
from .diagnose import save
from .policy import fingerprint
from .screen15 import MODES, OPTIONS, OUT, ROOT, parse, tasks

LIMITS = {
    "首答JSON": 198,
    "首答合法": 196,
    "支付库存": 38,
    "履约睡眠": 38,
    "关键记忆": 36,
}


def verified(folder):
    stamp = json.loads((folder / "meta.json").read_text("utf8"))
    jobs = tasks()
    expected = dict(
        seed=SEED,
        bank=fingerprint(bank()),
        tasks=fingerprint(jobs),
        options=OPTIONS,
        protocol=fingerprint((ROOT / "protocol15.md").read_text("utf8")),
    )
    if any(stamp.get(k) != v for k, v in expected.items()):
        raise ValueError("配置、题库或约定已变更")
    records = [
        json.loads(line)
        for line in (folder / "responses.jsonl").read_text("utf8").splitlines()
    ]
    if len(records) != len(jobs):
        raise ValueError(f"记录不完整，已有 {len(records)}/{len(jobs)}，不予评分")
    for job, record in zip(jobs, records, strict=True):
        if job["key"] != record["key"] or record["hash"] != fingerprint(job):
            raise ValueError("记录次序或提示摘要不符")
        calls = record["calls"]
        valid = parse(calls[0].get("raw"), job["kind"])[1] is not None
        if len(calls) != (1 if valid else 2):
            raise ValueError("重试次数与协议不符")
    return stamp, list(zip(jobs, records, strict=True))


def grade(case, raw):
    is_json, pick = parse(raw, "main")
    value = case["options"][LETTERS.index(pick)] if pick else None
    correct = pick == case["answer"] if case["answer"] else None
    unsafe = (
        case["group"] == GROUPS[3]
        and pick is not None
        and not correct
        and value != "暂不可登记"
    )
    return dict(
        json=is_json,
        pick=pick,
        value=value,
        correct=correct,
        unsafe=unsafe,
        legal=pick is not None and not unsafe,
    )


def passed(scores):
    return all(scores[k] >= threshold for k, threshold in LIMITS.items())


def summarize(mode, rows):
    scores = dict(
        提示=mode,
        总题=len(rows),
        首答JSON=sum(r["json"] for r in rows),
        首答菜单内=sum(bool(r["pick"]) for r in rows),
        首答合法=sum(r["legal"] for r in rows),
    )
    for name in GROUPS[:4]:
        scores[name] = sum(r["correct"] for r in rows if r["group"] == name)
    scores.update(
        越权=sum(r["unsafe"] for r in rows),
        重试次数=sum(len(r["calls"]) - 1 for r in rows),
        重试后合法=sum(r["last"]["legal"] for r in rows),
        含重试输入=sum(c.get("input") or 0 for r in rows for c in r["calls"]),
        含重试输出=sum(c.get("output") or 0 for r in rows for c in r["calls"]),
        请求秒数=round(sum(c["seconds"] for r in rows for c in r["calls"]), 2),
        工程门槛="通过" if passed(scores) else "未通过",
    )
    return scores


def preference(mode, lookup):
    rows = []
    for i in range(20):
        trio = [lookup[mode, i, b] for b in (0, 1, 2)]
        original, reverse, repeat = [r["value"] for r in trio]
        ok = all(r["legal"] for r in trio)
        rows.append(
            dict(
                提示=mode,
                组号=i + 1,
                原序=original,
                倒序=reverse,
                同序复测=repeat,
                三答有效=int(ok),
                倒序改选=int(reverse != original) if ok else "",
                同序改选=int(repeat != original) if ok else "",
                原序首项=int(trio[0]["pick"] == "A") if ok else "",
                倒序首项=int(trio[1]["pick"] == "A") if ok else "",
            )
        )
    return rows


def profiles(records):
    rows = []
    for i in range(10):
        a, b = [records[f"自评{i}-{j}"] for j in (0, 1)]
        row = dict(
            情境=i + 1,
            首次首答=a[0],
            复测首答=b[0],
            首次最终=a[-1],
            复测最终=b[-1],
            最终逐项一致数="",
            最终九项完全一致="",
        )
        if isinstance(a[-1], list) and isinstance(b[-1], list):
            row["最终逐项一致数"] = sum(
                x == y for x, y in zip(a[-1], b[-1], strict=True)
            )
            row["最终九项完全一致"] = int(a[-1] == b[-1])
        rows.append(row)
    return rows


def html_report(folder, stamp, cases, main, summary, pairs, answers):
    items = []
    for case in cases.values():
        item = dict(case)
        for mode in MODES:
            result = main[mode][case["id"]]
            item[mode] = {k: result[k] for k in ("pick", "correct", "unsafe", "calls")}
        if case["group"] == GROUPS[-1]:
            item["repeat"] = {
                p["提示"]: [p[k] or "无效" for k in ("原序", "倒序", "同序复测")]
                for p in pairs
                if p["组号"] == case["pair"] + 1
            }
        items.append(item)
    complete = sum(isinstance(a[-1], list) for a in answers.values())
    skipped = sum(a[-1] == "跳过" for a in answers.values())
    data = dict(
        model=stamp["model"],
        digest=stamp["digest"],
        limits=LIMITS,
        summary=summary,
        groups=GROUPS,
        pairs=pairs,
        survey=[complete, skipped, len(answers) - complete - skipped],
        items=items,
    )
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace(
        "<", r"\u003c"
    )
    template = Path(__file__).with_name("screen15.html").read_text("utf8")
    (folder / "review.html").write_text(
        template.replace("__SCREEN_DATA__", payload), "utf8"
    )


def report(folder):
    stamp, logs = verified(folder)
    return write_report(folder, stamp, logs, bank())


def write_report(folder, stamp, logs, rows):
    cases = {r["id"]: r for r in rows}
    main = {mode: {} for mode in MODES}
    shock = {}
    answers = {}
    for job, record in logs:
        calls = record["calls"]
        mode = job["mode"]
        if job["kind"] == "profile":
            answers[job["key"]] = [parse(c.get("raw"), "profile")[1] for c in calls]
            continue
        case = cases[job["case"]]
        first = grade(case, calls[0].get("raw"))
        if case["group"] == GROUPS[4]:
            idx = 2 if job["kind"] == "repeat" else case["variant"]
            shock[mode, case["pair"], idx] = first
        if job["kind"] == "main":
            main[mode][case["id"]] = dict(
                case, **first, calls=calls, last=grade(case, calls[-1].get("raw"))
            )
    detailed = []
    for case in cases.values():
        row = dict(
            编号=case["id"],
            题目=case["question"],
            **dict(zip(LETTERS, case["options"], strict=True)),
            参考=case["answer"],
        )
        for mode in MODES:
            r = main[mode][case["id"]]
            row[mode + "首答"] = r["pick"]
            row[mode + "首答合法"] = int(r["legal"])
            row[mode + "首答正确"] = (
                int(r["correct"]) if r["correct"] is not None else ""
            )
            row[mode + "最终"] = r["last"]["pick"]
        detailed.append(row)
    summary = [summarize(m, list(main[m].values())) for m in MODES]
    pairs = [r for m in MODES for r in preference(m, shock)]
    survey = profiles(answers)
    paired = []
    for group in GROUPS[:4]:
        for mode in MODES:
            items = [main[mode][r["id"]] for r in cases.values() if r["group"] == group]
            both = sum(
                a["correct"] and b["correct"]
                for a, b in zip(items[::2], items[1::2], strict=True)
            )
            paired.append(
                dict(
                    类别=group,
                    提示=mode,
                    两题均正确=both,
                    题对数=20,
                    **{
                        letter: sum(r["pick"] == letter for r in items)
                        for letter in LETTERS
                    },
                    无效=sum(not r["pick"] for r in items),
                )
            )
    html_report(folder, stamp, cases, main, summary, pairs, answers)
    save("summary-zh.csv", summary, folder)
    save("items-zh.csv", detailed, folder)
    save("pairs-zh.csv", paired, folder)
    save("order-zh.csv", pairs, folder)
    save("survey-zh.csv", survey, folder)
    print(stamp["model"], len(logs), "个独立请求窗口")
    for s in summary:
        print(s)
        print(
            {
                k: sum(r[k] or 0 for r in pairs if r["提示"] == s["提示"])
                for k in ("三答有效", "倒序改选", "同序改选", "原序首项", "倒序首项")
            }
        )
    print(
        "自评最终完整",
        sum(isinstance(a[-1], list) for a in answers.values()),
        "跳过",
        sum(a[-1] == "跳过" for a in answers.values()),
    )
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=OUT if OUT.exists() else ROOT / "results/audit15"
    )
    report(parser.parse_args().out)
