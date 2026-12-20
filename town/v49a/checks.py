"""Assess paired decisions before the three-day study. Report coverage, including invalids."""

from collections import defaultdict
from statistics import mean

from .. import launch29, policy
from ..pilot49 import __main__ as pilot


def paired_results(rows):
    # Require the same complete pairs for both versions. Do not impute invalid answers.
    work = defaultdict(dict)
    invitations = defaultdict(list)
    for row in rows:
        key = row["model"], row["resident"]
        if row["slot"] == "work":
            work[key][row["variant"], row["order"]] = row
        else:
            invitations[key, row["variant"]].append(row)
    pairs = [
        group
        for group in work.values()
        if len(group) == 8 and all(item["valid"] for item in group.values())
    ]
    if not pairs:
        raise ValueError("没有可配对的有效题")
    output = {"pairs": len(pairs), "total": len(work)}
    for version in ("old", "new"):
        items = [r for r in rows if r["variant"] == version]
        questions = [r for r in items if r["slot"] == "work"]
        replies = [r for r in items if r["slot"] == "reply"]
        base = [p[version, "base"] for p in pairs]
        reverse = [p[version, "workReverse"] for p in pairs]
        first = mean(r["workRank"] == 1 for r in base + reverse)
        switches = {}
        for order in ("repeat", "workReverse", "tired"):
            switches[order] = mean(
                p[version, order]["pick"] != p[version, "base"]["pick"] for p in pairs
            )
        output[version] = {
            "work": len(questions),
            "valid": sum(r["valid"] for r in questions),
            "first": first,
            "bothFirst": sum(
                a["workRank"] == b["workRank"] == 1 for a, b in zip(base, reverse, strict=True)
            ),
            "reversalExcess": switches["workReverse"] - switches["repeat"],
            "changes": switches,
            "replyValid": sum(r["valid"] for r in replies),
            "replyCount": len(replies),
            "replySolved": sum(
                any(r["valid"] for r in group)
                for (_, variant), group in invitations.items()
                if variant == version
            ),
            "meanWorkInput": round(mean(r["input"] for r in questions), 2),
        }
    return output


def evaluate(proof):
    results = launch29.read(pilot.OUTPUT / "results.json")
    manifest = launch29.read(pilot.FOLDER / "manifest.json")
    if policy.fingerprint(results) != proof["results"] or len(results) != manifest["count"]:
        raise ValueError("诊断回执与统计不符")
    by_model = {
        model: paired_results([row for row in results if row["model"] == model])
        for model in sorted({row["model"] for row in results})
    }
    total = paired_results(results)
    old, new = total["old"], total["new"]
    bounds = manifest["checks"]
    tests = {
        "工作有效率": new["valid"] / new["work"] >= bounds["workValidityMin"],
        "分模型有效率": len(by_model) == 5
        and all(
            group["new"]["valid"] / group["new"]["work"] >= bounds["perModelMin"]
            for group in by_model.values()
        ),
        "首位选择增幅": new["first"] - old["first"] <= bounds["maxAddedFirstRate"],
        "换序净变化增幅": new["reversalExcess"] - old["reversalExcess"]
        <= bounds["maxAddedReverseExcess"],
        "单人邀约覆盖": new["replySolved"] == bounds["replyCasesRequired"],
    }
    return {"passed": all(tests.values()), "checks": tests, "overall": total, "models": by_model}
