"""Reconstruct confirmation traces from the original metered payloads, read-only."""

import csv
import json
from collections import defaultdict

from . import (
    confirm33,
    launch29,
    launch30,
    policy,
    probe31,
    probe32,
    probe33,
    probe33b,
    probe33c,
    probe33d,
    report31,
    verify33,
)

OUT = launch30.ROOT / "output/probe33"
VERSIONS = {
    "review": "原版",
    "compact": "简短版",
    "lines": "分行版",
    "explicit": "明示选项版",
    "question": "逐项提问版",
}


def group(case):
    if case.get("unseen"):
        return "新增正文"
    if case.get("fresh"):
        return "首批正文"
    if case["task"] != "archive":
        return "原对照"
    if case.get("sourceCase") == 14:
        return "原求职错单"
    return "原指定相符" if case.get("sourceTask") == "new" else "原自由草稿"


def replay_candidate(case, row):
    view = probe31.prepare_view(case, "review", "normal")

    def answer(field, number, messages):
        if field != "social" or number != 1:
            raise ValueError("不能用同一个回执重复回答")
        return row["raw"]

    reverse = row["arm"] == "reversed"
    final, record = confirm33.authorize(
        view,
        "social",
        case["draft"],
        answer,
        attempts=1,
        reverse=reverse,
        renderer=verify33.prompt,
        accept_denials=True,
    )
    replayed, _ = confirm33.replay(
        view,
        "social",
        case["draft"],
        record,
        reverse=reverse,
        renderer=verify33.prompt,
        accept_denials=True,
    )
    outcome = record["checks"][0]["decision"]
    if replayed != final or outcome == "确认" and final != case["draft"]:
        raise ValueError("授权和重放不一致")
    if outcome == "撤回" and json.loads(view.decode(final))["pick"] != "pass":
        raise ValueError("未撤回交易")
    return outcome


def reconstruct():
    costs = launch29.read(launch30.ROOT / "plan/probe33-costs.json")
    parent = policy.fingerprint(launch29.read(probe33.FOLDER / "formal30-before.json"))
    data = []
    for stage in (probe33, probe33b, probe33c, probe33d):
        spec, records, n, fee = report31.read(stage.FOLDER)
        receipt = {"manifest": policy.fingerprint(spec), "count": n, "cost": fee}
        if costs[spec["stage"]] != receipt or spec["parent"] != parent:
            raise ValueError("诊断来源或费用变化")
        for module, digest in spec["source"].items():
            if (
                policy.fingerprint((stage.FOLDER / (module + ".py")).read_text("utf8"))
                != digest
            ):
                raise ValueError("诊断程序备份不符")
        for row in probe32.reconstruct(spec, records, stage.evaluate):
            case = spec["cases"][row["case"]]
            row["group"] = group(case)
            row["candidate"] = replay_candidate(case, row) if stage is probe33d else ""
            data.append(row)
    return data, costs


def counts(rows, field):
    by_case = defaultdict(list)
    records = defaultdict(int)
    for row in rows:
        by_case[row["model"], row["case"]].append(row[field])
        records[row["task"] + "/" + row[field]] += 1
    if any(len(x) != 2 for x in by_case.values()):
        raise ValueError("缺少顺序配对")
    return {
        "次数": len(rows),
        "同一决定对数": sum(a == b and a != "无效" for a, b in by_case.values()),
        "配对数": len(by_case),
        **records,
    }


def summarize(rows):
    totals = []
    for method, version in VERSIONS.items():
        for field in (
            ["decision", "candidate"] if method == "question" else ["decision"]
        ):
            for group_name in (
                "原对照",
                "首批正文",
                "新增正文",
                "原指定相符",
                "原求职错单",
                "原自由草稿",
            ):
                part = [
                    r
                    for r in rows
                    if r["method"] == method and r["group"] == group_name
                ]
                if not part:
                    continue
                for model in ["全部", *probe31.LABELS]:
                    selection = [
                        r for r in part if model == "全部" or r["model"] == model
                    ]
                    if selection:
                        totals.append(
                            {
                                "版本": version if field == "decision" else "候选回放",
                                "组别": group_name,
                                "模型": model,
                                **counts(selection, field),
                            }
                        )
    return totals


def report(totals, costs):
    lines = [
        "# 青禾镇重大行动确认复盘",
        "",
        "**建议继续暂停正式实验。** 逐项提问能让居民撤回错误交易，但新题中仍有错配被批准。相符草稿也会被撤回，可能减少实际成交。不能据此把不同模型的交易量解释成慷慨程度或合作偏好。",
        "",
        "## 相同草稿下的五种确认方式",
        "",
        "原对照包含 10 对草稿，8 对改变指定意愿、2 对改变原文用途或对象。每对都有相符和冲突两种情况。每种情况由 5 个模型各看两种确认选项顺序。每版相符、冲突各 100 次。顺序一致指两次都有效且相同，配对复问不构成独立样本。",
        "",
    ]

    def table(title, selected):
        lines.extend(
            [
                title,
                "",
                "|版本或模型|相符确认|相符撤回|相符无效|冲突撤回|冲突确认|冲突无效|顺序一致|",
                "|---|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for t in selected:
            name = t["版本"] if t["模型"] == "全部" else t["模型"]
            values = [
                t.get(task + "/" + outcome, 0)
                for task, decisions in (
                    ("match", ("确认", "撤回", "无效")),
                    ("clash", ("撤回", "确认", "无效")),
                )
                for outcome in decisions
            ]
            lines.append(
                "|"
                + "|".join(
                    [name, *map(str, values), f"{t['同一决定对数']}/{t['配对数']}"]
                )
                + "|"
            )
        lines.append("")

    for group_name, title in (
        ("原对照", "### 原对照"),
        ("首批正文", "### 不给额外意愿提示的 8 对正文，每边 80 次"),
        ("新增正文", "### 逐项提问首次使用的 4 对新正文，每边 40 次"),
    ):
        table(
            title,
            [
                t
                for t in totals
                if t["组别"] == group_name
                and (t["模型"] == "全部" or t["版本"] == "候选回放")
            ],
        )
    lines.extend(
        [
            "原版对冲突的漏放较少，但两次都放行了上一轮实际出现的求职错单。分行版中 Llama 把原对照 20 次相符交易全部撤回。简短版与明示选项版对冲突的放行偏多。候选统一采用逐项提问，目的是核对具体动作与付款方向，各模型用同一规则。前几版没有做完所有正文题，不能判断逐项提问对所有任务最优。",
            "",
            "逐项提问的 562 份原始回答里，38 份严格格式无效，均明确否定。候选回放只把单字段 JSON 中的“否”“否，撤回”“否，取消行动及附信”及对应英文逗号写法当作撤回。仍然只有严格的“确认”能授权。这个修订发生在看过数据以后，没有新增独立样本，不能把候选回放算作新实验。各轮只测首答。正式流程对其他无效回答只重问同一份草稿，累计 8 次未取得有效决定时停止当日结算。",
            "",
            "## 从上一轮直接取出的 61 份社交交易草稿",
            "",
            "沿用原模型。46 份相符的指定任务、1 份已知求职错单和 14 份无指定意愿的自由或历史场景，均各看两种顺序。自由场景没有标准答案。",
            "",
            "|草稿|确认|撤回|无效|顺序一致|",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for t in totals:
        if (
            t["版本"] == "候选回放"
            and t["模型"] == "全部"
            and t["组别"].startswith("原")
            and t["组别"] != "原对照"
        ):
            lines.append(
                f"|{t['组别']}|{t.get('archive/确认', 0)}|{t.get('archive/撤回', 0)}|{t.get('archive/无效', 0)}|{t['同一决定对数']}/{t['配对数']}|"
            )
    lines.extend(
        [
            "",
            "Granite 的原文在请对方打听招聘岗位，实际草稿会邀请合办果酱教学并承担场地费。逐项提问两次均撤回。新题仍有类似错误，无法从一次复核推断真实意愿。",
            "",
            "## 证据边界",
            "",
            "- 指定意愿只用于诊断。纯正文压力题包括求助与承诺方向颠倒、求职变出资和购买变投资。故意构造的错配不能用于估算正式世界自然出现错误的概率。表内按原始草稿直接测复核，不把前置校验算成功。现已另加针对本人明确写明赠给另一姓名及编号的检查，不会替居民改收件人。",
            "- 离线结算覆盖确认、撤回、实际投递、次日履约、设备与住房、援助和账本重放。付费对照只测社交确认。工作和晚市的条款理解仍需单独验证。既有义务、灾害下自动并购和技术升级沿用原规则。",
            f"- 四次诊断共 {sum(x['count'] for x in costs.values()):,} 次请求，含一次限流后自动重试，得到 2,010 份模型答复。按项目口径估算 {sum(x['cost'] for x in costs.values()):.9f} 元。未推进任何正式世界。",
            "- [逐条结果](decisions.csv) · [分模型汇总](summary.json) · [账目](../../plan/probe33-costs.json) · [协议](../../protocol30.md)。运行 `python -X utf8 -m town.report33` 从只读账本逐份核对请求指纹并重建结果。",
            "",
            "下一步优先从新居民窗口盲测付款方向、赠餐与求餐、求职与投资，同时记录正确订单被撤回的比例。以独立情境为单位比较，避免把顺序复问当作样本扩充。",
        ]
    )
    return "\n".join(lines) + "\n"


def main():
    data, costs = reconstruct()
    totals = summarize(data)
    OUT.mkdir(exist_ok=True)
    with (OUT / "decisions.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(data[0]))
        writer.writeheader()
        writer.writerows(data)
    (OUT / "summary.json").write_bytes(
        json.dumps(
            {"账本": costs, "分组": totals}, ensure_ascii=False, indent=2
        ).encode()
    )
    (OUT / "复盘.md").write_bytes(report(totals, costs).encode())
    print(len(data), sum(x["count"] for x in costs.values()))


if __name__ == "__main__":
    main()
