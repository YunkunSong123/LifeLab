"""Export denominators and observed results separately for each job and experiment arm."""

import csv
from collections import Counter, defaultdict

from .. import engine, industry
from . import jobs, stress


def ratio(counts, key, divisor="shifts"):
    return round(counts[key] / counts[divisor], 5) if counts[divisor] else ""


def write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerows(rows)


def export(folder, results):
    expected = [(seed, arm) for seed in stress.SEEDS for arm in (False, True)]
    if [(r["seed"], r["career49"]) for r in results] != expected:
        raise ValueError("职业对照种子或分组不完整")
    by_job = defaultdict(Counter)
    worlds = [
        [
            "种子",
            "版本",
            "完整日",
            "初始居民存活",
            "死亡人数",
            "居民人日",
            "零餐人日",
            "最长连续零餐天数",
            "日均幸福度",
            "日均基尼",
            "末90日均基尼",
            "期末基尼",
            "工作班次",
            "班末精力低于15的班次",
            "班末平均精力",
            "工作日日末精神负荷",
            "受雇班次",
            "受雇班均工资",
            "独自经营班次",
            "独自经营班均损益",
        ]
    ]
    names = {False: "原规则", True: "职业差异"}
    for result in results:
        revised = result["career49"]
        total = result["totals"]
        if total["完整日"] != stress.DAYS:
            raise ValueError("世界尚未跑完")
        counts = Counter()
        for name, data in result["occupations"].items():
            by_job[revised, name].update(data)
            counts.update(data)
        worlds.append(
            [
                result["seed"],
                names[revised],
                total["完整日"],
                result["survivingFounders"],
                sum(result["deaths"].values()),
                total["居民日"],
                total["零餐人日"],
                total["最长连续零餐"],
                result["meanDailyHappiness"],
                round(result["meanGini"], 5),
                round(result["last90Gini"], 5),
                result["final"]["gini"],
                counts["shifts"],
                counts["exhausted"],
                ratio(counts, "endEnergy"),
                ratio(counts, "drive"),
                counts["employee"],
                ratio(counts, "wages", "employee"),
                counts["solo"],
                ratio(counts, "profit", "solo"),
            ]
        )
    write_csv(folder / "世界对照.csv", worlds)
    careers = [
        [
            "职业",
            "行业",
            "版本",
            "兴趣类别",
            "起始劳动产出百分比",
            "熟练增幅百分点",
            "额外波动上下限百分比",
            "每小时基础耗能",
            "每小时基础精神负荷",
            "班次",
            "日均参与人数",
            "班均工时",
            "班末平均精力",
            "班末精力低于15比例",
            "工作日日末精神负荷",
            "零产出比例",
            "受雇班次",
            "受雇班均工资",
            "独自经营班次",
            "独自经营班均损益",
            "独自经营亏损比例",
            "工作心情刺激均值",
            "工作日日末幸福度",
        ]
    ]
    for index, name in enumerate(engine.JOBS):
        profile = jobs.JOBS[index]
        for revised, version in names.items():
            row = by_job[revised, name]
            parameters = (
                [
                    profile.interest,
                    profile.start,
                    profile.growth,
                    profile.spread,
                    profile.energy,
                    profile.pressure,
                ]
                if revised
                else ["", 100, 0, 0, 5, 2]
            )
            careers.append(
                [
                    name,
                    industry.SECTORS[index],
                    version,
                    *parameters,
                    row["shifts"],
                    round(row["shifts"] / (len(stress.SEEDS) * stress.DAYS), 4),
                    ratio(row, "hours"),
                    ratio(row, "endEnergy"),
                    ratio(row, "exhausted"),
                    ratio(row, "drive"),
                    ratio(row, "zeroOutput"),
                    row["employee"],
                    ratio(row, "wages", "employee"),
                    row["solo"],
                    ratio(row, "profit", "solo"),
                    ratio(row, "loss", "solo"),
                    ratio(row, "impulse") if revised else "",
                    ratio(row, "happy"),
                ]
            )
    write_csv(folder / "职业对照.csv", careers)
