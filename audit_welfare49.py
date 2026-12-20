"""Reproduce registered responses and compare two post-hoc readings of monthly surveys."""

import argparse
import csv
import json
import sqlite3
import zipfile
from collections import defaultdict, deque
from contextlib import closing
from statistics import mean, median

from town import choice31, economy, engine, launch29, policy, probes21, server
from town.v48c import recovery
from town.v49j import checks, study

MODELS = {
    "Qwen/Qwen3-8B": "Qwen",
    "ibm-granite/granite-4.2-8b": "Granite",
    "mistralai/ministral-8b-2512": "Mistral",
    "THUDM/GLM-4-9B-0414": "GLM",
    "meta-llama/llama-3.1-8b-instruct": "Llama",
}
EXPLICIT = ("满意度", "满意程度", "满意分数")
GENERIC = ("满意", "评分", "score")
ALIASES = EXPLICIT + GENERIC
DOMAINS = ("饮食分", "睡眠分", "健康分", "休闲分", "社交分")
DAILY = (
    "当日心情",
    "近7日心情",
    "生活质量",
    *DOMAINS,
    "原幸福度",
    "净资产",
    "休闲分钟",
)
ALL = "全体"


def coverage_days(person, price):
    """Whole days with no new income or asset sales, using ordinary housing costs."""
    cash = person["cash"] - person.get("loan", 0) - person.get("rentDebt", 0)
    available = max(0, cash)
    rent = 1 if person.get("home") else 3
    # A partial pack cannot cover another complete three-meal day without buying a pack.
    packs = person["saved_food"] // economy.SERVINGS_PER_UNIT
    if price <= 0 or not 0 <= person["saved_food"] <= economy.PANTRY_CAPACITY:
        raise ValueError("食材价格或存粮异常")
    return min(available // rent, (available + packs * price) // (rent + price))


def resident_row(world, person, model, history):
    minutes = person["minutes"]
    sleep = minutes.get("睡眠", 0)
    leisure = minutes.get("休闲", 0)
    if sum(minutes.values()) != 1440 or min(minutes.values()) < 0:
        raise ValueError("作息没有完整结算")
    if not -100 <= person["mood"] <= 100:
        raise ValueError("心情超出登记范围")
    history.append(person["mood"])
    # Exclude money and immediate emotion. Do not count study or social time twice.
    parts = {
        "饮食分": min(100, person["meals"] * 100 / 3),
        "睡眠分": min(100, sleep * 100 / 480),
        "健康分": 100 * (1 - person["strain"] / 8),
        "休闲分": leisure * 100 / max(1, 1440 - sleep),
        "社交分": 100 - person["social_need"],
    }
    if not all(0 <= score <= 100 for score in parts.values()):
        raise ValueError("生活质量分项越界")
    return {
        "日": world["day"],
        "模型": model,
        "居民": person["id"],
        "当日心情": person["mood"],
        "近7日心情": mean(history),
        "心情窗口天数": len(history),
        "生活质量": mean(parts.values()),
        **parts,
        "保障天数": coverage_days(person, world["price"]),
        "原幸福度": person["welfare"],
        "净资产": engine.net_worth(world, person),
        "现金": person["cash"],
        "设备贷款": person.get("loan", 0),
        "欠租": person.get("rentDebt", 0),
        "家中余餐": person["saved_food"],
        "食材包价": world["price"],
        "标准日住房费": 1 if person.get("home") else 3,
        "实吃餐数": person["meals"],
        "睡眠分钟": sleep,
        "休闲分钟": leisure,
        "健康负担": person["strain"],
        "病休": int(bool(person["sick"])),
        "未满足社交需求": person["social_need"],
    }


def review_answer(reply, record):
    """Keep the registered decision intact. The same two extra readings apply to every model."""
    if record["kind"] != "满意度":
        raise ValueError("只允许复核月度满意度问卷")
    raw = reply.get("raw")
    if reply.get("refusal") or reply.get("finish") == "length":
        raw = None
    status, value = probes21.score_reply(raw, "满意度", numbered=True)
    if (status, value) != (record["status"], record["value"]):
        raise ValueError("问卷与登记评分不符")
    result = {
        "登记状态": status,
        "原评分": value,
        "复核字段": "",
        "明确复核分": value,
        "含别名复核分": value,
        "复核判定": {"有效": "登记有效", "跳过": "跳过", "无效": "无效"}[status],
    }
    if status != "无效":
        return result
    if reply.get("finish") == "length":
        return dict(result, 复核判定="截断")
    if reply.get("refusal") or reply.get("redacted"):
        return dict(result, 复核判定="拒答或隐藏")
    if reply.get("error") or reply.get("finish") != "stop":
        return dict(result, 复核判定="未正常完成")
    try:
        answer = choice31.parse(raw)
    except ValueError:
        return dict(result, 复核判定="结构无效或重复键")
    if len(answer) != 1:
        return dict(result, 复核判定="字段数量不符")
    key, score = next(iter(answer.items()))
    if key not in ALIASES:
        return dict(result, 复核判定="字段含义不符")
    if type(score) is not int or not 0 <= score <= 10:
        return dict(result, 复核判定="分值不合规")
    result.update(复核字段=key, 含别名复核分=score, 复核判定="仅扩展复核")
    if key in EXPLICIT:
        result.update(明确复核分=score, 复核判定="明确满意度字段")
    return result


def verify_wave(db, spec, world, survey):
    """Check every physical attempt against the day's actual router, prompt, cost and score."""
    seed, day = world["seed"], world["day"]
    calls = db.execute(
        "SELECT k,model,digest,fee,reply FROM calls WHERE k GLOB ?",
        (f"{seed}/{day}/*/probe/*",),
    ).fetchall()
    bounds = {"seed": seed, "start": day - 1, "end": day, "cap": study.budget(spec)}
    with study.runtime(spec), closing(sqlite3.connect(":memory:")) as scratch:
        scratch.execute("CREATE TABLE calls(k PRIMARY KEY,model,digest,fee,reply)")
        checks.verify_surveys(scratch, calls, bounds, world, spec, survey)


def checked_survey(db, key, model, record):
    attempts = db.execute(
        "SELECT model,digest,reply FROM calls WHERE k=? OR k GLOB ?",
        (key, key + "/net/[0-9]*"),
    ).fetchall()
    if len({digest for _, digest, _ in attempts}) != 1:
        raise ValueError(f"问卷缺失或重试请求不一致 {key}")
    replies = []
    for route, _, blob in attempts:
        if route != model or blob is None:
            raise ValueError(f"问卷模型或回执不符 {key}")
        reply = server.unpack(blob)
        if not reply.get("error"):
            replies.append(reply)
    if len(replies) != 1:
        raise ValueError(f"没有唯一的成功问卷回执 {key}")
    return {
        **review_answer(replies[0], record),
        "模型标识": model,
        "请求键": key,
        "请求指纹": attempts[0][1],
        "网络重试次数": len(attempts) - 1,
    }


def aggregate(day, group, people):
    days = [row["保障天数"] for row in people]
    return {
        "日": day,
        "模型": group,
        "存活人数": len(people),
        **{key: mean(row[key] for row in people) for key in DAILY},
        "保障天数中位数": median(days),
        "人均保障天数": mean(days),
        "不足1天人数": sum(x < 1 for x in days),
        "不足7天人数": sum(x < 7 for x in days),
        "负净资产人数": sum(row["净资产"] < 0 for row in people),
    }


def rating_summary(day, group, responses):
    result = {"日": day, "模型": group, "问卷数": len(responses)}
    for key in ("原评分", "明确复核分", "含别名复核分"):
        ratings = [r[key] for r in responses if r[key] is not None]
        result[key + "人数"] = len(ratings)
        result[key + "均值"] = mean(ratings) if ratings else None
    result["明确补认"] = result["明确复核分人数"] - result["原评分人数"]
    result["仅扩展补认"] = result["含别名复核分人数"] - result["明确复核分人数"]
    result["跳过"] = sum(r["登记状态"] == "跳过" for r in responses)
    result["截断"] = sum(r["复核判定"] == "截断" for r in responses)
    result["其他未识别"] = (
        len(responses) - result["含别名复核分人数"] - result["跳过"] - result["截断"]
    )
    return result


def all_ratings(answers):
    """Pool forms, not monthly averages. A resident may appear in several waves."""
    rows = []
    for group in (ALL, *MODELS.values()):
        selected = [r for r in answers if group == ALL or r["模型"] == group]
        if selected:
            rows.append(rating_summary("全期", group, selected))
    return rows


def collect(db, spec, arm, through):
    if json.loads(db.execute("SELECT spec FROM meta").fetchone()[0]) != spec:
        raise ValueError("登记与运行库不一致")
    seed, last = db.execute(
        "SELECT seed,MAX(day) FROM worlds JOIN frames USING(id) WHERE id=?", (arm,)
    ).fetchone()
    end = last if through is None else through
    if last is None or end < 1 or end > last:
        raise ValueError(f"世界 {arm} 尚未结算所需日期，最近结算日为 {last}")
    routes = spec["assignments"][str(seed)]
    histories = defaultdict(lambda: deque(maxlen=7))
    daily, individuals, surveys, answers, events = [], [], [], [], []
    # The runner only appends closed days. Read one day at a time to release SQLite
    # read locks promptly while the live writer is recording later requests.
    for day in range(1, end + 1):
        row = db.execute(
            "SELECT model,surveys,stats FROM frames JOIN decisions USING(id,day) "
            "WHERE id=? AND day=?",
            (arm, day),
        ).fetchone()
        if not row:
            raise ValueError(f"第 {day} 天缺少完整存档")
        world, survey, stats = (
            server.unpack(row[0]),
            server.unpack(row[1]),
            json.loads(row[2]),
        )
        if (world["day"], world["seed"], world["initial"]) != (day, seed, len(routes)):
            raise ValueError("世界、日期或初始居民数量不符")
        if day % 30 == 0:
            verify_wave(db, spec, world, survey)
        shock = world.get("shock")
        if shock and shock["start"] == day:
            events.append(
                {"事件": shock["name"], "开始日": day, "计划结束日": shock["end"]}
            )
        groups = defaultdict(list)
        ratings = defaultdict(list)
        for i, route in enumerate(routes):
            person = world["people"][i]
            if person["id"] != i:
                raise ValueError("居民编号与分组不一致")
            if not person["alive"]:
                continue
            group = MODELS[route]
            item = resident_row(world, person, group, histories[i])
            individuals.append(item)
            groups[group].append(item)
            groups[ALL].append(item)
            if day % 30 or person["age"] < 18:
                continue
            probes = [q for q in survey.get(str(i), []) if q["kind"] == "满意度"]
            if len(probes) != 1:
                raise ValueError(f"第 {day} 天居民 {i} 满意度记录缺失或重复")
            key = f"{seed}/{day}/{i}/probe/满意度"
            response = {
                "日": day,
                "模型": group,
                "居民": i,
                **checked_survey(db, key, route, probes[0]),
            }
            answers.append(response)
            ratings[group].append(response)
            ratings[ALL].append(response)
        if stats["founders"] != len(groups[ALL]):
            raise ValueError("在世初始居民分母不符")
        for label in (ALL, *MODELS.values()):
            if groups[label]:
                daily.append(aggregate(day, label, groups[label]))
            if ratings[label]:
                surveys.append(rating_summary(day, label, ratings[label]))
    if not daily:
        raise ValueError("没有可分析的存活居民")
    return daily, individuals, surveys, answers, events


def rounded(row):
    return {k: round(v, 5) if isinstance(v, float) else v for k, v in row.items()}


def write_csv(file, rows):
    with file.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rounded(row) for row in rows)


def export(arm, through=None):
    spec = launch29.read(study.REGISTRATION)
    if spec != launch29.read(study.FOLDER / "manifest.json"):
        raise ValueError("运行目录与登记不一致")
    with recovery.read_only(study.FOLDER) as db:
        daily, people, survey, answers, events = collect(db, spec, arm, through)
    end = daily[-1]["日"]
    cumulative = all_ratings(answers)
    folder = study.OUTPUT / "welfare" / f"world-{arm}-d{end:03d}"
    folder.mkdir(parents=True, exist_ok=True)
    totals = []
    for group in (ALL, *MODELS.values()):
        selected = [r for r in people if group == ALL or r["模型"] == group]
        if selected:
            result = aggregate(end, group, selected)
            result["居民人天"] = result.pop("存活人数")
            for key in ("不足1天", "不足7天", "负净资产"):
                result[key + "人天"] = result.pop(key + "人数")
            del result["近7日心情"]
            totals.append(result)
    tables = {
        "各模型每日.csv": daily,
        "逐居民每日.csv": people,
        "全期按人天.csv": totals,
        "月度满意度.csv": survey,
        "全期满意度.csv": [
            {k.replace("人数", "份数"): v for k, v in row.items()} for row in cumulative
        ],
        "满意度复核明细.csv": answers,
        "事件.csv": events,
    }
    for filename, records in tables.items():
        if records:
            write_csv(folder / filename, records)
    data = {
        "arm": arm,
        "end": end,
        "stage": spec["stage"],
        "registration": policy.fingerprint(spec),
        "daily": list(map(rounded, daily)),
        "summary": list(map(rounded, totals)),
        "surveys": list(map(rounded, survey)),
        "allRatings": list(map(rounded, cumulative)),
        "explicit": EXPLICIT,
        "generic": GENERIC,
        "events": events,
    }
    template = study.ROOT / "welfare49_report.html"
    payload = json.dumps(
        data, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )
    html = template.read_text(encoding="utf8").replace(
        "__DATA__", payload.replace("<", r"\u003c")
    )
    report = folder / "居民生活与经济保障.html"
    report.write_text(html, encoding="utf8")
    with zipfile.ZipFile(
        folder.with_suffix(".zip"), "w", zipfile.ZIP_DEFLATED
    ) as package:
        package.write(report, report.name)
        for filename, records in tables.items():
            if records:
                package.write(folder / filename, filename)
    print(
        f"世界 {arm} 已核对 {end} 个结算日、{len(people)} 人天、{len(answers)} 份月度问卷"
    )
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="只读核验并导出 0.49j 已结算日的居民福祉和问卷复核结果"
    )
    parser.add_argument("--world", type=int, choices=(1, 2), default=1)
    parser.add_argument(
        "--through", type=int, help="最后纳入的结算日，默认取当前已结算日期"
    )
    args = parser.parse_args()
    export(args.world, args.through)
