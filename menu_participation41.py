"""Count distinct participants per settled day, without changing any town."""

import argparse
import csv
import json
import sqlite3
import zlib
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from town import daily40, engine, industry, server, structure

try:
    import orjson
except ImportError:
    orjson = None


ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output/menu41"
JOBS = engine.JOBS
ACTIVITIES = daily40.ACTIVITIES
OUTINGS = [*engine.ACTS, "见面交谈"]
ROLES = ("自营", "受雇", "雇主")
MOVES = {"seek": "求职", "crew": "设备与招工", "pass": "放弃本次工作"}
MENU = ("可选", "选择")
WORK = (*MENU, "实际", *ROLES)
LEISURE = (*MENU, "指定完成", "自动安排", "实际")
CATALOG = {
    "工作": {
        "镇内开工": ("实际", *ROLES),
        "夜间自营": ("实际",),
        "外出务工": ("实际",),
        "转岗培训": ("实际",),
        "培训结业后首次复工": ("实际",),
        "指定职业": WORK,
        "求职": WORK,
        "设备与招工": WORK,
        "放弃本次工作": MENU,
    },
    "职业": {name: WORK for name in JOBS},
    "个人活动": {name: LEISURE for name in ACTIVITIES},
    "活动汇总": {
        "任一个人活动": LEISURE,
        "明确不指定": ("选择",),
        "未填写": ("人数",),
        "休闲技术缺失": ("人数",),
        "没有个人活动菜单": ("人数",),
    },
    "另行安排": {
        "技能课": ("选择", "实际"),
        "演出": ("选择", "实际"),
        "短休": ("实际",),
        "家庭交流": ("实际",),
        "任一双人活动": ("提议", "实际"),
    },
    "双人活动": {name: ("提议", "实际") for name in OUTINGS},
}


def unpack(blob):
    if orjson is not None:
        return orjson.loads(zlib.decompress(blob))
    return server.unpack(blob)


def participants(world, opened):
    """Identify participants from settled choices and positive-duration schedule blocks."""
    people = world["people"]
    groups = defaultdict(set)
    decisions = {}
    for event in world["evidence"]:
        if event["kind"] != "choice":
            continue
        key = event["actor"], event["slot"]
        if key in decisions:
            raise ValueError(f"同一天有重复选择 {key}")
        decisions[key] = event

    for p in people:
        if not p["alive"] or p["age"] < 18:
            continue
        actor = p["id"]
        schedule = [block for block in p["plan"] if block[1] > block[0]]
        job_blocks = [block for block in schedule if block[4] == "工作"]
        work = decisions.get((actor, "work"))
        if work:
            offered = set(work["menu"])
            pick = work["pick"]
            for code in offered | {"pass"}:
                if code.startswith("job"):
                    job = JOBS[int(code[3:])]
                    if job not in opened:
                        raise ValueError(f"菜单含未开放职业 {job}")
                    groups["职业", job, "可选"].add(actor)
                    groups["工作", "指定职业", "可选"].add(actor)
                else:
                    groups["工作", MOVES[code], "可选"].add(actor)
            if pick.startswith("job"):
                action = "指定职业"
                groups["职业", JOBS[int(pick[3:])], "选择"].add(actor)
            else:
                action = MOVES[pick]
            groups["工作", action, "选择"].add(actor)
        if job_blocks:
            # An employee's own work index can be stale. Use the employer's line.
            owner = p if p["worker"] is None else people[p["worker"]]
            job = JOBS[owner["work"]]
            role = p["labor_days"][-1]
            if job not in opened or role not in ROLES:
                raise ValueError(f"实际职业或劳动身份异常 {actor} {job} {role}")
            if any(block[2] != job and block[2] != "夜间自营" for block in job_blocks):
                raise ValueError(f"职业与实际排班不符 {actor} {job}")
            if job_blocks[0][2] == "夜间自营":
                groups["工作", "夜间自营", "实际"].add(actor)
            for measure in ("实际", role):
                groups["职业", job, measure].add(actor)
                groups["工作", "镇内开工", measure].add(actor)
                if work:
                    groups["工作", action, measure].add(actor)
            if work and pick.startswith("job") and job != JOBS[int(pick[3:])]:
                raise ValueError("主动选职与实际工作不符")
        if p.get("away"):
            groups["工作", "外出务工", "实际"].add(actor)
        if p.get("returned") == world["day"]:
            groups["工作", "培训结业后首次复工", "实际"].add(actor)

        request = p.get("leisure40")
        if request:
            for name in ACTIVITIES:
                groups["个人活动", name, "可选"].add(actor)
            if request["choice"]:
                groups["个人活动", request["choice"], "选择"].add(actor)
            elif request["declined"]:
                groups["活动汇总", "明确不指定", "选择"].add(actor)
            elif "leisure" in decisions[actor, request["slot"]].get("技术未执行", ()):
                groups["活动汇总", "休闲技术缺失", "人数"].add(actor)
            else:
                groups["活动汇总", "未填写", "人数"].add(actor)
        else:
            groups["活动汇总", "没有个人活动菜单", "人数"].add(actor)

        purchase = decisions.get((actor, "market"), {}).get("extras", {}).get("extra")
        if purchase in ("技能课", "演出"):
            groups["另行安排", purchase, "选择"].add(actor)
        outing = decisions.get((actor, "social"), {}).get("extras", {}).get("outing")
        if outing:
            groups["双人活动", outing, "提议"].add(actor)
        for start, end, name, _, category in schedule:
            if name == "转岗培训":
                groups["工作", name, "实际"].add(actor)
            elif name in ("演出", "技能课", "短休", "家庭交流"):
                groups["另行安排", name, "实际"].add(actor)
            elif category == "社交":
                groups["双人活动", name, "实际"].add(actor)
            elif category in ("休闲", "学习") and name in ACTIVITIES:
                directed = (
                    request and request["choice"] == name and request["start"] == start
                )
                if directed and request["minutes"] != end - start:
                    raise ValueError("指定休闲时长与日程不符")
                measure = "指定完成" if directed else "自动安排"
                groups["个人活动", name, measure].add(actor)
                groups["个人活动", name, "实际"].add(actor)

    for metric in LEISURE:
        groups["活动汇总", "任一个人活动", metric] = set().union(
            *(groups["个人活动", name, metric] for name in ACTIVITIES)
        )
    for metric in ("提议", "实际"):
        groups["另行安排", "任一双人活动", metric] = set().union(
            *(groups["双人活动", name, metric] for name in OUTINGS)
        )
    for category, name, metric in groups:
        if metric not in CATALOG[category][name]:
            raise ValueError(f"统计项目未定义 {category} {name} {metric}")
    return groups


def check(world, groups):
    audit = world["decisionAudit"]
    for metric, key in (
        ("可选", "个人活动可选"),
        ("选择", "个人活动指定"),
        ("指定完成", "个人活动完成"),
    ):
        if len(groups["活动汇总", "任一个人活动", metric]) != audit.get(key, 0):
            raise ValueError(f"个人活动{metric}与日检不符")
    for name in OUTINGS:
        if len(groups["双人活动", name, "实际"]) != 2 * audit.get(
            "共同活动/" + name, 0
        ):
            raise ValueError(f"双人活动与日检不符 {name}")
    for name in ("技能课", "演出"):
        payers = {a for a, _, _, item in world["ledger"] if item == name}
        if payers != groups["另行安排", name, "实际"]:
            raise ValueError(f"{name}日程与付款不符")
    shifts = sum(bool(p["minutes"].get("工作")) for p in world["people"] if p["alive"])
    if shifts != sum(len(groups["职业", name, "实际"]) for name in JOBS):
        raise ValueError("职业总人数与工作分钟不符")


def read_counts(folder, start, end):
    path = (folder / "study.sqlite").resolve()
    totals = defaultdict(Counter)
    daily = {}
    opened_days = defaultdict(list)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        spec = json.loads(db.execute("SELECT spec FROM meta WHERE id=1").fetchone()[0])
        labels = {item["model"]: item["label"] for item in spec["models"]}
        for first in range(start, end + 1, 12):
            # Release the SQLite read snapshot before decoding each batch.
            frames = db.execute(
                "SELECT day, model FROM frames WHERE id=1 AND day BETWEEN ? AND ? ORDER BY day",
                (first, min(end, first + 11)),
            ).fetchall()
            for day, blob in frames:
                world = unpack(blob)
                if world["day"] != day or not world["cfg"].get("daily40"):
                    raise ValueError(f"第{day}天快照或个人活动协议不符")
                routes = spec["assignments"][str(world["seed"])]
                opened = {JOBS[i] for i in structure.occupations(world, JOBS)}
                for job in opened:
                    opened_days[job].append(day)
                groups = participants(world, opened)
                check(world, groups)
                daily[day] = Counter({key: len(ids) for key, ids in groups.items()})
                totals["全镇"].update(daily[day])
                for key, actors in groups.items():
                    for actor in actors:
                        model = (
                            labels[routes[actor]]
                            if actor < len(routes)
                            else "未分配模型"
                        )
                        totals[model][key] += 1
    if list(daily) != list(range(start, end + 1)):
        raise ValueError("指定时间内有未结算日，不能当作零人参与")
    for key, count in totals["全镇"].items():
        if sum(row[key] for label, row in totals.items() if label != "全镇") != count:
            raise ValueError(f"各模型参与人数与全镇不符 {key}")
    return daily, totals, opened_days


def export(path, rows, days, opened_days, daily=False):
    metrics = ("可选", "选择", "提议", "指定完成", "自动安排", "实际", *ROLES, "人数")
    with path.open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out)
        prefix = "" if daily else "日均"
        writer.writerow(
            [
                "日" if daily else "范围",
                "类别",
                "项目",
                "行业",
                "职业开放天数",
                *(prefix + k for k in metrics),
                "实际人日",
            ]
        )
        for label, counts in rows.items():
            for category, items in CATALOG.items():
                for name, fields in items.items():
                    job = category == "职业"
                    sector = industry.SECTORS[JOBS.index(name)] if job else ""
                    available = len(opened_days[name]) if job else ""
                    if daily and job:
                        available = int(label in opened_days[name])
                    values = []
                    for metric in metrics:
                        count = counts[category, name, metric]
                        value = count if daily else round(count / days, 6)
                        values.append(value if metric in fields else "")
                    raw = counts[category, name, "实际"] if "实际" in fields else ""
                    writer.writerow(
                        [label, category, name, sector, available, *values, raw]
                    )


def report(path, start, end, counts, opened_days, models):
    days = end - start + 1

    def avg(group, item, metric="实际"):
        return f"{counts[group, item, metric] / days:.3f}"

    def table(header, rows):
        lines.append("")
        lines.append("| " + " | ".join(header) + " |")
        lines.append("| " + " | ".join(["---"] + ["---:"] * (len(header) - 1)) + " |")
        lines.extend("| " + " | ".join(row) + " |" for row in rows)
        lines.append("")

    def period(job):
        opened = opened_days[job]
        if not opened:
            return "全期未开放"
        if len(opened) == days:
            return "全期开放"
        if opened[-1] < end:
            return f"第 {opened[-1] + 1} 天退出"
        return f"第 {opened[0]} 天开放"

    lines = [
        f"# 世界一 · 第 {start}–{end} 天日均参与人数",
        "",
        (
            f"统计每天在世的成年居民。每人每天每项只算一次，累计参与人日除以全部 {days} 天，包含未开放和无人参加的日子。"
            "同一天可参加多项活动，不同项目的人数不能直接相加。"
        ),
        "",
        "## 工作与培训",
        "",
        (
            f"日均 {avg('工作', '镇内开工')} 人在镇内实际工作，其中自营 {avg('工作', '镇内开工', '自营')} 人、"
            f"受雇 {avg('工作', '镇内开工', '受雇')} 人、雇主 {avg('工作', '镇内开工', '雇主')} 人。"
            f"夜间自营 {avg('工作', '夜间自营')} 人已计入自营。另有外出务工 {avg('工作', '外出务工')} 人、"
            f"转岗培训 {avg('工作', '转岗培训')} 人、培训结业后首次复工 {avg('工作', '培训结业后首次复工')} 人。"
        ),
    ]
    table(
        ["早市最终选择", "可选", "选择", "实际开工", *ROLES],
        [
            [
                name,
                *(
                    avg("工作", name, k) if k in CATALOG["工作"][name] else "—"
                    for k in WORK
                ),
            ]
            for name in ("指定职业", *MOVES.values())
        ],
    )
    lines.extend(
        [
            "早市统计使用复核后生效的选择。履行既有合同、夜间自营也算实际开工，即使当天早市没有选择。求职或招工未成后转为自营的人仍按最初选择归行。",
            "",
            "## 各职业",
            "",
            (
                "可选指当日菜单包含该职业，报名仅指本人直接选定这一职业。"
                "实际开工要求工作时间大于零，受雇者按雇主安排的实际工种，夜班按本人当日生产工种。开工不保证有产出或成交。"
            ),
        ]
    )
    table(
        ["职业", "开放情况", "可选", "报名", "实际开工", *ROLES],
        [
            [job, period(job), *(avg("职业", job, k) for k in WORK)]
            for job in sorted(JOBS, key=lambda job: -counts["职业", job, "实际"])
        ],
    )
    lines.extend(
        [
            "## 个人活动",
            "",
            (
                f"每天平均 {avg('活动汇总', '任一个人活动', '可选')} 人获得菜单，"
                f"{avg('活动汇总', '明确不指定', '选择')} 人明确选择「不指定」，"
                f"{avg('活动汇总', '未填写', '人数')} 人漏填，"
                f"{avg('活动汇总', '休闲技术缺失', '人数')} 人因格式错误未能指定，"
                f"{avg('活动汇总', '没有个人活动菜单', '人数')} 人没有菜单。"
            ),
            "",
            "指定完成只算本人指定且日程吻合的时间块。自动安排指引擎另行填入的同名活动。两者可在同一人同一天出现，实际参与取并集。双人活动另计。",
        ]
    )
    table(
        ["个人活动", "主动指定", "指定完成", "自动安排", "实际参与"],
        [
            [name, *(avg(group, name, k) for k in LEISURE[1:])]
            for group, name in [
                *(("个人活动", name) for name in ACTIVITIES),
                ("活动汇总", "任一个人活动"),
            ]
        ],
    )
    lines.extend(
        [
            "## 另行安排",
            "",
            (
                f"演出每天平均 {avg('另行安排', '演出', '选择')} 人申请、{avg('另行安排', '演出')} 人实际观看。"
                f"技能课每天平均 {avg('另行安排', '技能课', '选择')} 人申请、{avg('另行安排', '技能课')} 人实际参加。"
                f"短休 {avg('另行安排', '短休')} 人，家庭交流 {avg('另行安排', '家庭交流')} 人。"
            ),
            "",
            "双人活动的提议按提出日期统计，参加按实际见面日期统计，双方各计一人。可跨天履约，也可由系统抽取活动，不能用参加人数除以提议人数计算成功率。",
        ]
    )
    table(
        ["双人活动", "本人提议", "实际参加"],
        [
            [name, avg(group, name, "提议"), avg(group, name)]
            for group, name in [
                *(
                    ("双人活动", name)
                    for name in sorted(
                        OUTINGS, key=lambda s: -counts["双人活动", s, "实际"]
                    )
                ),
                ("另行安排", "任一双人活动"),
            ]
        ],
    )
    lines.append("## 分模型日均参与人数")
    fields = [
        ("工作", "镇内开工", "实际"),
        ("工作", "镇内开工", "受雇"),
        ("工作", "镇内开工", "雇主"),
        ("活动汇总", "任一个人活动", "选择"),
        ("活动汇总", "任一个人活动", "指定完成"),
        ("另行安排", "任一双人活动", "实际"),
    ]
    table(
        [
            "模型",
            "镇内开工",
            "其中受雇",
            "其中雇主",
            "指定个人活动",
            "指定完成",
            "参加双人活动",
        ],
        [
            [model, *(f"{row[key] / days:.3f}" for key in fields)]
            for model, row in sorted(models.items())
        ],
    )
    lines.append(
        "数据取自世界一日末快照。配套 CSV 的空白表示该列不适用，0 表示统计过且无人参加。逐模型汇总按登记的居民编号分组。"
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=ROOT / "runs/formal34")
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--end", type=int, default=513)
    args = parser.parse_args()
    if not 1 <= args.start <= args.end:
        parser.error("日期范围无效")
    daily, totals, opened_days = read_counts(args.folder, args.start, args.end)
    OUT.mkdir(parents=True, exist_ok=True)
    prefix = f"participation_{args.folder.name}_{args.start}-{args.end}"
    town = totals.pop("全镇")
    export(OUT / (prefix + "_daily.csv"), daily, len(daily), opened_days, daily=True)
    export(OUT / (prefix + "_summary.csv"), {"全镇": town}, len(daily), opened_days)
    export(OUT / (prefix + "_models.csv"), totals, len(daily), opened_days)
    report(OUT / (prefix + ".md"), args.start, args.end, town, opened_days, totals)
    print(OUT / (prefix + ".md"))


if __name__ == "__main__":
    main()
