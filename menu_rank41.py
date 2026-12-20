"""Read only settled world-one decision logs and measure displayed menu positions."""

import argparse
import csv
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from town import daily40, policy, server

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "output/menu41"
MODELS = {
    "Qwen/Qwen3-8B": "Qwen",
    "THUDM/GLM-4-9B-0414": "GLM",
    "ibm-granite/granite-4.2-8b": "Granite",
    "meta-llama/llama-3.1-8b-instruct": "Llama",
    "mistralai/ministral-8b-2512": "Ministral",
}


@dataclass
class Positions:
    n: int = 0
    first: int = 0
    top_three: int = 0
    expected_first: float = 0.0
    expected_three: float = 0.0
    short: int = 0

    def add(self, menu, pick):
        size = len(menu)
        rank = menu.index(pick) + 1
        self.n += 1
        self.first += rank == 1
        self.top_three += rank <= 3
        self.expected_first += 1 / size
        self.expected_three += min(3, size) / size
        self.short += size <= 3

    def rates(self):
        return [
            value / self.n
            for value in (
                self.first,
                self.expected_first,
                self.top_three,
                self.expected_three,
            )
        ]


def is_job(action):
    return action.startswith("job") and action[3:].isdigit()


@dataclass
class Exposure:
    first: int = 0
    first_picked: int = 0
    other: int = 0
    other_picked: int = 0


def compare_items(cells, key, menu, pick, include):
    _, _, actor, slot = key.split("/")
    for index, item in enumerate(menu):
        if not include(item):
            continue
        cell = cells[actor, slot, item, len(menu)]
        if index == 0:
            cell.first += 1
            cell.first_picked += pick == item
        else:
            cell.other += 1
            cell.other_picked += pick == item


def paired_rates(cells):
    first = other = weight = paired = 0
    first_total = other_total = 0
    for cell in cells.values():
        count = min(cell.first, cell.other)
        if count:
            first += count * cell.first_picked / cell.first
            other += count * cell.other_picked / cell.other
            first_total += cell.first
            other_total += cell.other
            weight += count
            paired += 1
    if not weight:
        return None
    return paired, first_total, other_total, weight, first / weight, other / weight


def work(row, obs, draft, counts, positions, matched):
    mapping = row["mapping"]
    options = [item["编号"] for item in obs["选项"]]
    menu = [mapping[code] for code in options]
    if set(options) != set(mapping) or len(set(menu)) != len(menu):
        raise ValueError("工作菜单编号或映射不一一对应")
    pick = mapping[draft["pick"]]
    final = row["result"][0]
    if pick != final and (pick, final) != ("crew", "pass"):
        raise ValueError("未识别的工作复核结果")
    counts["工作窗口"] += 1
    counts["工作重答窗口"] += row["answerNumber"] > 1
    counts["工作额外回答"] += row["answerNumber"] - 1
    counts["招工复核后未报名"] += pick != final
    compare_items(matched["具体职业"], row["key"], menu, pick, is_job)
    positions["工作全菜单"].add(menu, pick)
    positions["工作复核后全菜单"].add(menu, final)
    if len(menu) > 3:
        positions["工作全菜单（长度大于3）"].add(menu, pick)
    if is_job(pick):
        counts["具体职业"] += 1
        positions["具体职业在全菜单"].add(menu, pick)
        jobs = [item for item in menu if is_job(item)]
        positions["仅具体职业"].add(jobs, pick)
    elif pick in ("pass", "seek", "crew"):
        counts[pick] += 1
        positions[pick + "在全菜单"].add(menu, pick)
    else:
        raise ValueError(f"未识别的工作选项 {pick}")


def leisure(row, obs, draft, slot, counts, positions, matched):
    menu = obs["可选顶层字段及合法值"].get("leisure")
    receipt = row["receipt"].get("个人休闲")
    if menu is None and receipt is None:
        return
    if not receipt or not menu or sorted(menu) != sorted(daily40.OPTIONS):
        raise ValueError("个人活动菜单与回执不符")
    pick = receipt["指定"]
    if pick != draft.get("leisure", "未填写"):
        raise ValueError("个人活动原答与回执不符")
    scope = "工作时" if slot == "work" else "晚市时"
    counts[scope + "休闲菜单"] += 1
    if pick == "未填写":
        counts[scope + ("技术缺失" if row.get("leisureMiss41") else "未填")] += 1
        return
    compare_items(
        matched["具体活动"],
        row["key"],
        menu,
        pick,
        lambda item: item in daily40.ACTIVITIES,
    )
    positions["休闲已填"].add(menu, pick)
    positions[scope + "休闲已填"].add(menu, pick)
    if pick == daily40.DECLINE:
        counts[scope + "不指定"] += 1
        positions["不指定在休闲全菜单"].add(menu, pick)
    else:
        counts[scope + "主动指定"] += 1
        positions["指定活动在休闲全菜单"].add(menu, pick)
        positions[scope + "指定活动在休闲全菜单"].add(menu, pick)
        activities = [item for item in menu if item != daily40.DECLINE]
        positions["仅具体活动"].add(activities, pick)


def measure(path, start, end):
    counts = defaultdict(Counter)
    groups = defaultdict(lambda: defaultdict(Positions))
    matched = defaultdict(lambda: defaultdict(lambda: defaultdict(Exposure)))
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        records = db.execute(
            "SELECT day, log FROM decisions WHERE id=1 AND day BETWEEN ? AND ? ORDER BY day",
            (start, end),
        )
        expected = start
        for day, blob in records:
            if day != expected:
                raise ValueError(f"第 {expected} 天没有日末决策")
            expected += 1
            for key, row in server.unpack(blob).items():
                slot = key.rsplit("/", 1)[1]
                if slot not in ("work", "market"):
                    continue
                model = row["route"]
                if row["status"] != "valid" or row["key"] != key:
                    raise ValueError(f"{key} 决策记录异常")
                obs = json.loads(row["messages"][1]["content"])
                record = row.get("confirmation33")
                raw = record["draft"] if record else row["attempts"][-1]["raw"]
                if policy.fingerprint(raw) != row["draftHash33"]:
                    raise ValueError(f"{key} 草稿校验失败")
                draft = json.loads(raw)
                if slot == "work":
                    work(row, obs, draft, counts[model], groups[model], matched[model])
                leisure(
                    row, obs, draft, slot, counts[model], groups[model], matched[model]
                )
        if expected != end + 1:
            raise ValueError(f"第 {expected} 天尚无日末决策")
    return counts, groups, matched


def write_csv(prefix, counts, groups):
    fields = [
        "工作窗口",
        "工作重答窗口",
        "工作额外回答",
        "具体职业",
        "pass",
        "seek",
        "crew",
        "招工复核后未报名",
    ]
    for scope in ("工作时", "晚市时"):
        fields.extend(
            scope + name
            for name in ("休闲菜单", "主动指定", "不指定", "未填", "技术缺失")
        )
    with (OUTPUT / f"{prefix}_counts.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as out:
        writer = csv.writer(out)
        writer.writerow(["模型", *fields])
        for model in sorted(counts):
            writer.writerow([model, *(counts[model][field] for field in fields)])
    with (OUTPUT / f"{prefix}.csv").open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(
            [
                "模型",
                "口径",
                "样本数",
                "菜单不超过3项",
                "首位次数",
                "前三次数",
                "首位比例",
                "首位随机基线",
                "前三比例",
                "前三随机基线",
            ]
        )
        for model in sorted(groups):
            for name, result in sorted(groups[model].items()):
                writer.writerow(
                    [
                        model,
                        name,
                        result.n,
                        result.short,
                        result.first,
                        result.top_three,
                        *(round(rate, 8) for rate in result.rates()),
                    ]
                )


def comparison_table(matched):
    lines = [
        "## 同一居民面对同一选项时，放在首位会选得更多吗？",
        "",
        (
            "以具体职业或具体活动的每次展示为单位。按模型、居民、窗口类型、选项和完整菜单长度分组，"
            "只保留该选项在首位和非首位都出现过的组。休闲的工作窗口和晚市窗口分开匹配。"
            "不参与、求职、招工和明确不指定均计作没有选中该具体选项，漏填休闲的窗口不计入活动比较。"
        ),
        "",
        (
            "每组分别计算两种位置的选中次数除以各自展示次数，再用两种展示次数的较小值对两侧取相同权重。"
            "此次比较看的是某一选项出现时被选中的比例。下文的位置表则看已选答案落在第几位，分母不同。"
        ),
        "",
        "| 选项 | 模型 | 匹配组 | 首位展示 | 其他位展示 | 权重合计 | 首位选中率 | 其他位选中率 | 差值（百分点） |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for domain in ("具体职业", "具体活动"):
        for model in sorted(matched):
            result = paired_rates(matched[model][domain])
            label = MODELS.get(model, model)
            if result is None:
                lines.append(f"| {domain} | {label} | 0 | 0 | 0 | 0 | — | — | — |")
                continue
            n, first_count, other_count, weight, first, other = result
            lines.append(
                f"| {domain} | {label} | {n:,} | {first_count:,} | {other_count:,} | "
                f"{weight:,} | {first:.1%} | {other:.1%} | {100 * (first - other):+.1f} |"
            )
    lines.extend(
        [
            "",
            (
                "同一居民跨日重复出现，同一窗口可展示多项。匹配未固定当天资源、职业收益、其他选项或先前经历，"
                "这些展示次数不能视作独立样本，差异只描述关联，不能推定因果。"
            ),
            "",
        ]
    )
    return lines


def write_report(prefix, run, start, end, counts, groups, matched):
    report = [
        f"# 青禾镇世界一 · 第 {start}–{end} 天的菜单位置与选择",
        "",
        (
            f"数据取自 `runs/{run}/study.sqlite` 中世界一连续 {end - start + 1} 天的日末决策。"
            "每个窗口只计一次，使用通过校验、尚未交易复核的答复。"
            "撤回招工不会被记成主动选择“不参与”。"
        ),
        "",
        "## 每组实际选择次数",
        "",
        "| 模型 | 工作窗口 | 具体职业 | 求职 | 招工 | 不参与 | 工作重答窗口 | 复核后未招工 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for model in sorted(counts):
        c = counts[model]
        report.append(
            f"| {MODELS.get(model, model)} | {c['工作窗口']:,} | {c['具体职业']:,} | "
            f"{c['seek']:,} | {c['crew']:,} | {c['pass']:,} | {c['工作重答窗口']:,} | "
            f"{c['招工复核后未报名']:,} |"
        )
    report.extend(
        [
            "",
            (
                "重答窗口指主回答的 `answerNumber` 大于 1，排除网络重试和交易复核。"
                "工作窗口记录报名意向，不保证最终就业。"
            ),
            "",
            "| 模型 | 工作时提供休闲 | 晚市提供休闲 | 合计 | 主动指定 | 明确不指定 | 漏填 | 技术缺失 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for model in sorted(counts):
        c = counts[model]
        totals = [
            c["工作时" + key] + c["晚市时" + key]
            for key in ("休闲菜单", "主动指定", "不指定", "未填", "技术缺失")
        ]
        values = [c["工作时休闲菜单"], c["晚市时休闲菜单"], *totals]
        report.append(
            f"| {MODELS.get(model, model)} | "
            + " | ".join(f"{value:,}" for value in values)
            + " |"
        )
    report.extend(
        [
            "",
            *comparison_table(matched),
            "## 按实际位置计算",
            "",
            (
                "工作顺序按模型所见的“选项”数组逐项读取，再用编号映射还原动作。"
                "休闲顺序按“可选顶层字段及合法值”中的 `leisure` 数组读取。"
                "明确“不指定”有位置，漏填和技术缺失只计入次数表。"
            ),
            "",
            (
                "每个样本按对应列表长度 n 计算首位 1/n、前三 min(3,n)/n，再在组内取平均。"
                "这是假设选择与随机排列无关时的参考值。三项以内的列表必进前三。"
                "表中的差值为实际比例减参考值，单位为百分点。"
                "同一居民多次出现，选项内容、可用资源、重答和菜单长度也不同，差异不能单独证明位置导致选择。"
            ),
        ]
    )
    sections = [
        ("工作全菜单", "工作窗口的全部有效选择", "包括求职、招工、具体职业和不参与。"),
        ("pass在全菜单", "主动不参与工作", "只看选择 pass 的窗口，位置按原菜单计算。"),
        (
            "具体职业在全菜单",
            "选中具体职业时，在原菜单中的位置",
            "只看选中 job 编号的窗口，保留所有其他选项。",
        ),
        (
            "仅具体职业",
            "选中具体职业时，在职业子集中的位置",
            "保持原顺序，剔除求职、招工和不参与，再计算位置和基线。",
        ),
        ("休闲已填", "休闲的全部有效回答", "按原八项列表计算，包含明确不指定。"),
        (
            "指定活动在休闲全菜单",
            "主动指定活动时，在原菜单中的位置",
            "排除选择不指定的回答，保留该选项的位置。",
        ),
        (
            "不指定在休闲全菜单",
            "明确不指定休闲活动",
            "只看明确选择不指定的回答，按原八项列表计算。",
        ),
        (
            "仅具体活动",
            "主动指定活动时，在活动子集中的位置",
            "保持原顺序，剔除不指定，按余下七项重新计算。",
        ),
    ]
    for name, title, description in sections:
        report.extend(
            [
                "",
                f"### {title}",
                "",
                description,
                "",
                "| 模型 | 样本 | 首位 | 基线 | 差值 | 前三 | 基线 | 差值 |",
                "|---|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for model in sorted(groups):
            result = groups[model].get(name)
            label = MODELS.get(model, model)
            if not result:
                report.append(f"| {label} | 0 | — | — | — | — | — | — |")
                continue
            first, base1, three, base3 = result.rates()
            report.append(
                f"| {label} | {result.n:,} | {first:.1%} | {base1:.1%} | "
                f"{100 * (first - base1):+.1f} | {three:.1%} | {base3:.1%} | {100 * (three - base3):+.1f} |"
            )
    report.extend(
        [
            "",
            f"[次数明细]({prefix}_counts.csv) · [位置与基线明细]({prefix}.csv)",
            "",
            "位置明细另列工作时和晚市时的休闲选择、求职和招工、复核后工作结果，以及去掉短菜单后的工作位置。",
        ]
    )
    (OUTPUT / f"{prefix}.md").write_text("\n".join(report) + "\n", encoding="utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=ROOT / "runs/formal34")
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--end", type=int, default=513)
    args = parser.parse_args()
    start, end = args.start, args.end
    if start < 1 or end < start:
        parser.error("日期区间无效")
    path = args.folder.resolve() / "study.sqlite"
    counts, groups, matched = measure(path, start, end)
    prefix = f"ranks_{args.folder.name}_{start}_{end}"
    OUTPUT.mkdir(parents=True, exist_ok=True)
    write_csv(prefix, counts, groups)
    write_report(prefix, args.folder.name, start, end, counts, groups, matched)
    print(OUTPUT / f"{prefix}.md")


if __name__ == "__main__":
    main()
