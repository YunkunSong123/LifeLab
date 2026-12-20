"""Export all paired work answers, and separate actual activity from displayed jobs."""

import csv
import json
import re
from collections import Counter, defaultdict
from statistics import mean

from town import admit21, engine, launch29, policy, server
from town.pilot49 import __main__ as pilot
from town.v48.analysis import NAMES
from town.v48c import recovery
from town.v49a import checks, study


def csv_rows(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def diagnostic():
    manifest, _, queue = pilot.prepare(admit21.plan21())
    proof = launch29.read(pilot.FOLDER / "verified.json")
    if proof["manifest"] != policy.fingerprint(manifest):
        raise ValueError("诊断条件已变")
    metrics = checks.evaluate(proof)
    results = launch29.read(pilot.OUTPUT / "results.json")
    valid = defaultdict(dict)
    displayed = []
    for (_, route, item, _), row in zip(queue, results, strict=True):
        if row["model"] != route["label"].split()[0]:
            raise ValueError("题面与回执模型不符")
        if row["slot"] != "work":
            continue
        key = row["resident"], row["model"]
        work = row["orderShown"]
        if work != item.work:
            raise ValueError("选择顺序有变化")
        selected = row.get("pick")
        terms = None
        if row["variant"] == "new" and selected and selected.startswith("job"):
            sheet = json.loads(item.messages[1]["content"])
            preview = sheet["选项"][row["workRank"] - 1]["常规班估算"]
            estimate, energy, load, spread = map(float, re.findall(r"-?\d+(?:\.\d+)?", preview))
            terms = (estimate, energy, load, spread, "合兴趣" in preview)
        valid[key][row["variant"], row["order"]] = (row["valid"], terms)
        displayed.append(
            {
                "题目": row["resident"],
                "模型": row["model"],
                "版本": "新" if row["variant"] == "new" else "旧",
                "条件": {
                    "base": "原顺序",
                    "repeat": "原题重复",
                    "workReverse": "工作倒序",
                    "tired": "精力40",
                }[row["order"]],
                "工作实际展示顺序": "、".join(NAMES[key] for key in work),
                "选中行动": NAMES.get(selected, "无效"),
                "选中位置": row.get("workRank"),
                "休闲实际展示顺序": "、".join(row["leisureShown"]),
                "选择休闲": row.get("leisure"),
                "常规班估计毛利": terms[0] if terms else None,
                "常规班基础耗能": terms[1] if terms else None,
                "常规班精神负荷": terms[2] if terms else None,
                "常规班额外波动百分比": terms[3] if terms else None,
                "符合兴趣": terms[4] if terms else None,
            }
        )
    csv_rows(study.OUTPUT / "换序小测逐题记录.csv", displayed)
    chosen = [
        {condition: group["new", condition][1] for condition in ("base", "repeat", "tired")}
        for group in valid.values()
        if all(ok for ok, _ in group.values())
    ]
    same = [group for group in chosen if all(group.values())]
    metrics["sameDirectJobs"] = {
        "n": len(same),
        "means": {
            key: [mean(p[key][i] for p in same) for i in range(5)]
            for key in ("base", "repeat", "tired")
        },
        "lowerEnergyThanBase": {
            key: sum(p[key][1] < p["base"][1] for p in same) for key in ("repeat", "tired")
        },
        "higherEnergyThanBase": {
            key: sum(p[key][1] > p["base"][1] for p in same) for key in ("repeat", "tired")
        },
    }
    (study.OUTPUT / "配对检查.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf8"
    )
    return metrics


def participation(folder, output):
    records = defaultdict(Counter)
    leisure = defaultdict(Counter)
    days = 0
    with recovery.read_only(folder) as db:
        db.execute("BEGIN")
        for day, model, log in db.execute(
            "SELECT day,model,log FROM frames JOIN decisions USING(id,day) "
            "WHERE id=1 AND day>0 ORDER BY day"
        ):
            days += 1
            if days != day:
                raise ValueError("日期不连续")
            world = server.unpack(model)
            for row in server.unpack(log).values():
                if row["key"].endswith("/work"):
                    for rank, (job, _) in enumerate(row["menu41"]["position48"]["work"], 1):
                        if job.startswith("job"):
                            records[NAMES[job]]["shows"] += 1
                            records[NAMES[job]]["first"] += rank == 1
                    selected = row["result"][0]
                    if selected.startswith("job"):
                        records[NAMES[selected]]["direct"] += 1
            for person in world["people"]:
                if person.get("deathDay", day) < day:
                    continue
                shift = person.get("shift49")
                if shift:
                    group = records[shift["职业"]]
                    group["participants"] += 1
                    group["hours"] += shift["工时"]
                    group["stress"] += shift["工作精神负荷"]
                    group["energy"] += shift["基础耗能"]
                    group["mood"] += shift["工作心情刺激"]
                    if person["worker"] is not None:
                        group["employee"] += 1
                        group["pay"] += person["paid"]
                    elif not person["staff"]:
                        group["solo"] += 1
                        group["profit"] += person["profit"]
                plan = person.get("leisure40")
                if plan and plan["choice"]:
                    group = leisure[plan["choice"]]
                    group["chosen"] += 1
                    group["actual"] += bool(plan["minutes"])
                    group["minutes"] += plan["minutes"]
    if not days:
        raise ValueError("没有已结算的日子")
    rows = []
    for job in engine.JOBS:
        g = records[job]
        n = g["participants"]
        rows.append(
            {
                "职业": job,
                "已结算天数": days,
                "展示次数": g["shows"],
                "首位展示": g["first"],
                "直接报名": g["direct"],
                "实际参与人次": n,
                "日均实际人数": round(n / days, 3),
                "班均工时": round(g["hours"] / n, 2) if n else None,
                "班均基础耗能": round(g["energy"] / n, 2) if n else None,
                "班均精神负荷": round(g["stress"] / n, 2) if n else None,
                "班均工作心情刺激": round(g["mood"] / n, 2) if n else None,
                "受雇班次": g["employee"],
                "受雇班均工资": round(g["pay"] / g["employee"], 2) if g["employee"] else None,
                "独自经营班次": g["solo"],
                "独自经营班均损益": round(g["profit"] / g["solo"], 2) if g["solo"] else None,
            }
        )
    output.mkdir(exist_ok=True, parents=True)
    csv_rows(output / "职业参与.csv", rows)
    from town.daily40 import OPTIONS

    activities = []
    for title in OPTIONS:
        if title == "不指定":
            continue
        g = leisure[title]
        activities.append(
            {
                "休闲": title,
                "已结算天数": days,
                "指定人次": g["chosen"],
                "实际人次": g["actual"],
                "日均实际人数": round(g["actual"] / days, 3),
                "总分钟": g["minutes"],
            }
        )
    csv_rows(output / "休闲参与.csv", activities)
    return days, sum(r["实际参与人次"] for r in rows), sum(r["实际人次"] for r in activities)


if __name__ == "__main__":
    study.OUTPUT.mkdir(exist_ok=True, parents=True)
    print(diagnostic()["sameDirectJobs"])
    for source in (study.TRIAL, study.FOLDER):
        if (source / "study.sqlite").is_file():
            print(source.name, participation(source, study.OUTPUT / source.name))
