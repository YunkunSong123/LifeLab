"""Compare opportunities, actions and realized outcomes without editing either world."""

import csv
import json
import sqlite3
from collections import Counter
from contextlib import closing

from . import admit21, compare25, engine, industry, server
from .policy import fingerprint

ROOT = admit21.ROOT
SOURCE = ROOT / "runs" / "compare25"
OUT = ROOT / "output"


def agricultural(action):
    return action.startswith("job") and industry.SECTORS[int(action[3:])] == "农业"


def census(world, log, routes):
    """A no-meal day is counted once, even if the resident tried to eat repeatedly."""
    zero_fields = (
        "零餐人日",
        "零餐·无晚市窗口",
        "零餐·晚市回退",
        "零餐·未申请食材",
        "零餐·申请但未取得",
        "零餐·取得但未用餐",
        "零餐且有食材选项但未申请",
        "零餐且明确选零份",
        "零餐且选晚市不参与",
    )
    groups = {model: Counter(dict.fromkeys(zero_fields, 0)) for model in set(routes)}
    for person, model in zip(world["people"][: len(routes)], routes, strict=True):
        if not person["alive"]:
            continue
        counts = groups[model]
        counts["居民日"] += 1
        counts["用餐次数"] += person["meals"]
        counts["实际工作人日"] += person["minutes"].get("工作", 0) > 0
        prefix = f"{world['seed']}/{world['day']}/{person['id']}/"
        if person["meals"] == 0:
            counts["零餐人日"] += 1
            order = log.get(prefix + "market")
            if not order:
                reason = "无晚市窗口"
            elif order["status"] != "valid":
                reason = "晚市回退"
            elif int(order["receipt"]["申请份数"]) == 0:
                reason = "未申请食材"
                if any(
                    choice in ("1", "2", "3") for choice in order["mapping"].values()
                ):
                    counts["零餐且有食材选项但未申请"] += 1
                counts["零餐且明确选零份"] += order["result"][0] == "0"
                counts["零餐且选晚市不参与"] += order["result"][0] == "pass"
            elif (
                order["receipt"]["购入"]
                + order["receipt"]["自用库存"]
                + order["receipt"]["救济"]
                == 0
            ):
                reason = "申请但未取得"
            else:
                reason = "取得但未用餐"
            counts["零餐·" + reason] += 1
    for key, row in log.items():
        _, _, actor, slot = key.split("/")
        if row["route"] != routes[int(actor)]:
            raise ValueError("分配表与决策记录不符")
        counts = groups[row["route"]]
        counts["决策窗口"] += 1
        counts["重试"] += len(row["attempts"]) - 1
        counts["系统回退"] += row["status"] != "valid"
        if slot != "work":
            continue
        counts["工作窗口"] += 1
        if row["status"] != "valid":
            continue
        counts["有效工作窗口"] += 1
        pick = row["result"][0]
        offered = any(agricultural(a) for a in row["mapping"].values())
        counts["提供农业选项"] += offered
        counts["主动不参与"] += pick == "pass"
        counts["选择农业自营"] += agricultural(pick)
        counts["可尝试招聘"] += "crew" in row["mapping"].values()
        counts["尝试招聘"] += pick == "crew"
    return groups


def town_day(w, log, routes):
    people = census(w, log, routes)
    counts = Counter()
    for group in people.values():
        counts.update(group)
    market = w["market"]
    counts.update(
        {
            "食材供给": market["supply"],
            "有效需求": market["demand"],
            "食材产出": w["foodAudit"]["made"],
            "未售损耗": market["waste"],
            "成交与自用": market["sold"] + market["ownUse"],
            "实际雇主人日": sum(bool(p["staff"]) for p in w["people"] if p["alive"]),
        }
    )
    if sum(n for k, n in counts.items() if k.startswith("零餐·")) != counts["零餐人日"]:
        raise ValueError("零餐分类缺失")
    return counts, people


def rates(data):
    def ratio(a, b):
        return round(data[a] / data[b], 6) if data[b] else None

    return dict(
        零餐比例=ratio("零餐人日", "居民日"),
        主动不参与比例=ratio("主动不参与", "有效工作窗口"),
        农业选择比例=ratio("选择农业自营", "提供农业选项"),
        回退比例=ratio("系统回退", "决策窗口"),
    )


def read_arm(db, arm, spec):
    routes = spec["assignments"][str(compare25.SEED)]
    totals = Counter()
    models = {r["model"]: Counter() for r in spec["models"]}
    daily = []
    for day in range(1, compare25.DAYS + 1):
        w, log = compare25.frame(db, arm, day)
        counts, groups = town_day(w, log, routes)
        stat = engine.stats(w)
        daily.append(
            {
                "日": day,
                **counts,
                **rates(counts),
                "朋友关系": stat["ties"],
                "资产基尼": stat["gini"],
                "环境幸福": stat["happy"],
            }
        )
        totals.update(counts)
        for model, group in groups.items():
            models[model].update(group)
    for key, model, fee, receipt in db.execute(
        "SELECT k,model,fee,reply FROM calls WHERE k LIKE ?", (str(arm) + "/%",)
    ):
        call = server.unpack(receipt)
        usage = {
            "请求": 1,
            "计价元": fee,
            "输入": call.get("input", 0),
            "输出": call.get("output", 0),
            "截断": int(call.get("finish") == "length"),
            "传输错误": int(bool(call.get("error"))),
            "观察到推理": int(bool(call.get("thinking_observed"))),
        }
        if "/work/" in key:
            usage["工作输入"] = usage["输入"]
            usage["工作请求"] = 1
        models[model].update(usage)
        totals.update(usage)
    if totals["请求"] != totals["决策窗口"] + totals["重试"]:
        raise ValueError("调用和窗口不匹配")
    return dict(
        合计={**totals, **rates(totals)},
        每日=daily,
        模型={
            r["label"]: {**models[r["model"]], **rates(models[r["model"]])}
            for r in spec["models"]
        },
    )


def write_csv(path, rows):
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, restval=0)
        writer.writeheader()
        writer.writerows(rows)


def report():
    proof = json.loads((SOURCE / "verified.json").read_text("utf8"))
    spec = compare25.specification(admit21.plan21(), True)
    if not proof["live"] or proof["spec"] != fingerprint(spec):
        raise ValueError("仅接受已完成回放的真实对照")
    with closing(
        sqlite3.connect((SOURCE / "study.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("数据完整性异常")
        if (
            fingerprint(json.loads(db.execute("SELECT spec FROM meta").fetchone()[0]))
            != proof["spec"]
        ):
            raise ValueError("登记信息不符")
        arms = {label: read_arm(db, i, spec) for i, label in compare25.ARMS.items()}
        duration, fee = db.execute(
            "SELECT max(started+elapsed)-min(started),sum(fee) FROM calls"
        ).fetchone()
    if (
        sum(a["合计"]["请求"] for a in arms.values()) != proof["requests"]
        or fee > compare25.LIMIT
    ):
        raise ValueError("请求数或预算不符")
    result = dict(时长秒=duration, 总估算元=fee, **arms)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "comparison25.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), "utf8"
    )
    write_csv(
        OUT / "daily25.csv",
        [{"组别": label, **d} for label, a in arms.items() for d in a["每日"]],
    )
    write_csv(
        OUT / "models25.csv",
        [
            {"组别": label, "模型": m, **g}
            for label, a in arms.items()
            for m, g in a["模型"].items()
        ],
    )
    return result


if __name__ == "__main__":
    result = report()
    print(result["总估算元"], result["时长秒"])
    for arm in compare25.ARMS.values():
        print(arm, result[arm]["合计"])
