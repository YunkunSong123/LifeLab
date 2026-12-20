"""Matched comparisons of order changes with identical-prompt repeats."""

import json
from collections import Counter, defaultdict

from .. import launch29
from ..v46.report import verified
from . import cases, followup, grouped, menu, study


def valid(row, field):
    return row["valid"] and row[field] is not None


def matched(profiles, field, variants):
    reverse = "workReverse" if field == "pick" else "leisureReverse"
    rank = "workRank" if field == "pick" else "leisureRank"
    common = [
        group for group in profiles
        if all(valid(group[v, order], field) for v in variants for order in cases.ORDERS)
    ]
    result = {}
    for v in variants:
        changes = {}
        baseline = [g[v, "base"] for g in common]
        repeats = [g[v, "repeat"] for g in common]
        for order in (reverse, "rotate"):
            altered = [g[v, order] for g in common]
            counts = Counter()
            for a, b, c in zip(baseline, repeats, altered, strict=True):
                counts["改选"] += a[field] != c[field]
                counts["仅调序改选"] += a[field] == b[field] != c[field]
                counts["仅重问改选"] += a[field] == c[field] != b[field]
                counts["调序前后都选第一项"] += a[rank] == c[rank] == 1
                counts["调序前后选相同位置"] += a[rank] == c[rank]
            counts["比重问多改选"] = counts["仅调序改选"] - counts["仅重问改选"]
            changes[order] = dict(counts)
        result[v] = {
            "组数": len(common),
            "原样重问改选": sum(a[field] != b[field] for a, b in zip(baseline, repeats, strict=True)),
            **changes,
        }
    return result


def summarize(profiles, variants):
    result = {}
    for field in ("pick", "leisure"):
        result[field] = matched(profiles, field, variants)
    for v in variants:
        rows = [g[v, order] for g in profiles for order in cases.ORDERS]
        ok = [x for x in rows if x["valid"]]
        explicit = [x for x in ok if x["leisure"] is not None]
        result[v] = {
            "请求": len(rows), "有效": len(ok), "休闲明确": len(explicit),
            "截断": sum(x["truncated"] for x in rows),
            "输入均值": round(sum(x["input"] for x in rows) / len(rows), 1),
            "输出均值": round(sum(x["output"] for x in rows) / len(rows), 1),
            "费用": round(sum(x["cost"] for x in rows), 10),
            "选择具体职业": sum(x["pick"].startswith("job") for x in ok),
            "工作首项": sum(x["workRank"] == 1 for x in ok),
            "休闲首项": sum(x["leisureRank"] == 1 for x in explicit),
            "工作分布": Counter(x["pick"] for x in ok),
            "休闲分布": Counter(x["leisure"] for x in explicit),
            "本版工作": matched(profiles, "pick", [v])[v],
            "本版休闲": matched(profiles, "leisure", [v])[v],
            "与原编号配对": {
                field: matched(profiles, field, ("codes", v))
                for field in ("pick", "leisure")
            },
        }
    return result


def main():
    rows, proof = verified(study.FOLDER, study.OUTPUT)
    variants = menu.VARIANTS
    summary = {"核验": proof}
    if (followup.FOLDER / "verified.json").exists():
        additional, check = verified(followup.FOLDER, followup.OUTPUT)
        manifest = launch29.read(followup.FOLDER / "manifest.json")
        if (manifest["previousDatabase"] != proof["database"]
                or check["cost"] + proof["cost"] > study.CAP):
            raise ValueError("复测与主测不符")
        variants += (grouped.VARIANT, grouped.CODE_CUE)
        rows.extend(additional)
        summary["复测核验"] = check
    indexed = defaultdict(dict)
    for row in rows:
        group = indexed[row["model"], row["resident"]]
        key = row["variant"], row["order"]
        if key in group:
            raise ValueError("重复题")
        group[key] = row
    if len(indexed) != 80 or any(len(g) != len(variants) * len(cases.ORDERS) for g in indexed.values()):
        raise ValueError("对照样本不完整")
    summary["合计"] = summarize(list(indexed.values()), variants)
    summary["仅主测"] = summarize(list(indexed.values()), menu.VARIANTS)
    for model in sorted({k for k, _ in indexed}):
        summary[model] = summarize([g for (m, _), g in indexed.items() if m == model], variants)
    for seed in cases.SEEDS:
        summary[str(seed)] = summarize(
            [g for (_, k), g in indexed.items() if k.startswith(str(seed) + "/")], variants
        )
    path = study.OUTPUT / "菜单对照数据.json"
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), "utf8")
    print(path)


if __name__ == "__main__":
    main()
