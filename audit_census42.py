"""Read-only census of the stopped 0.34 town. One record per day, window and transfer."""

import csv
import gzip
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import ExitStack, closing
from pathlib import Path
from statistics import mean

from menu_participation41 import unpack
from town import engine, launch40, shocks

OUT = Path(__file__).resolve().parent / "output/audit42"
CONTROL = json.loads((OUT.parent / "menu41/control34.json").read_text("utf8"))


def classify(person, old, day, work, shop, people):
    minutes = person["minutes"].get("工作", 0)
    owner = person if person["worker"] is None else people[person["worker"]]
    base = engine.HOURS[owner["work"] // 3] if minutes else 0
    overtime = max(0, minutes - base * 60)
    trip = next(
        (b - a for a, b, title, _, _ in person["plan"] if title == "通勤去程"), 0
    )
    if shop:
        if shop["pick"] not in ("pass", "0"):
            reason = "已申请"
        elif "1" not in shop["menu"]:
            reason = "无可用食材选项"
        else:
            _, cash, price = person["foodRequest"]
            reason = "可购未选" if cash >= price else "可自取未选"
    elif person.get("away"):
        reason = "外出"
    else:
        block = next(b for b in person["plan"] if b[0] <= 1170 < b[1])
        reason = block[4] + "占用"
    reachable = bool(
        overtime
        and reason in ("工作占用", "通勤占用")
        and 540 + base * 60 + 30 * (base >= 5) + trip * 2 <= 1170
    )
    return {
        "日": day,
        "居民": person["id"],
        "早市选择": work.get("pick", ""),
        "职业": person["job"],
        "工作分钟": minutes,
        "超基础分钟": overtime,
        "单程通勤": trip,
        "基础工时可赶上晚市": int(reachable),
        "晚市": reason,
        "期初餐数": old["saved_food"],
        "全天实吃": person["meals"],
        "结余餐数": person["saved_food"],
        "连续零餐": person["fastDays"],
        "累计欠餐": person["mealDeficit"],
        "睡眠分钟": person["minutes"].get("睡眠", 0),
        "次日效率": person["capacity26"],
        "晨起现金": person["start"],
        "期末现金": person["cash"],
        "工资": person["paid"],
        "经营利润": person["profit"],
        "幸福": person["welfare"],
        "个人指定": (person.get("leisure40") or {}).get("choice"),
        "完成分钟": (person.get("leisure40") or {}).get("minutes", 0),
    }


def main():
    folder = launch40.FOLDER
    if (
        not (folder / "PAUSE").exists()
        or launch40.database_hash(folder) != CONTROL["databaseSHA256"]
    ):
        raise ValueError("封存状态不符")
    OUT.mkdir(parents=True, exist_ok=True)
    count = Counter()
    reasons = Counter()
    statuses = Counter()
    sectors = defaultdict(Counter)
    groups = defaultdict(Counter)
    routes = {}
    issues = []

    def require(condition, kind, *where):
        if not condition:
            issues.append([day, kind, *where])

    with ExitStack() as stack:

        def writer(name, fields):
            handle = stack.enter_context(
                gzip.open(
                    OUT / (name + ".csv.gz"), "wt", encoding="utf-8-sig", newline=""
                )
            )
            out = csv.writer(handle)
            out.writerow(fields)
            return out

        blocks = writer(
            "时间块",
            [
                "日",
                "居民",
                "开始分钟",
                "结束分钟",
                "活动",
                "地点编号",
                "类别",
                "自主个人时段",
            ],
        )
        calls = writer(
            "请求",
            [
                "请求键",
                "模型",
                "用途",
                "网络重试",
                "结束原因",
                "输入量",
                "输出量",
                "估算人民币",
                "请求指纹",
            ],
        )
        ledger = writer(
            "交易",
            ["日", "笔序", "付款", "收款", "币", "摘要", "付款后余额", "收款后余额"],
        )
        decisions = writer(
            "决策",
            [
                "键",
                "模型",
                "生效选择",
                "答复次数",
                "技术缺失",
                "公告或机制观察",
                "选中毛利预估",
                "菜单最高毛利预估",
                "实际服务结果",
                "实际订单缺口",
            ],
        )
        days = writer(
            "日检",
            [
                "日",
                "在世",
                "工作窗口",
                "晚市窗口",
                "社交窗口",
                "零餐",
                "早市后超时错过晚市",
                "财政期末",
                "食材生产",
                "报损",
                "当日异常数",
                "财产基尼负值置零",
                "幸福均值",
                "当日事件",
                "生效制度",
            ],
        )
        people_out = None
        db = stack.enter_context(
            closing(
                sqlite3.connect(
                    (folder / "study.sqlite").as_uri() + "?mode=ro", uri=True
                )
            )
        )
        for key, model, digest, fee, blob in db.execute(
            "SELECT k,model,digest,fee,reply FROM calls ORDER BY rowid"
        ):
            seed, date, actor, window, *_ = key.split("/")
            reply = unpack(blob)
            purpose = (
                "未结算" if date == "514" else "问卷" if window == "probe" else "决策"
            )
            count["请求/" + purpose] += 1
            if seed == "210801" and routes.setdefault(int(actor), model) != model:
                raise ValueError("人员路由变动 " + key)
            calls.writerow(
                [
                    key,
                    model,
                    purpose,
                    int("/net/" in key),
                    reply.get("error") or reply.get("finish"),
                    reply.get("input"),
                    reply.get("output"),
                    fee,
                    digest,
                ]
            )
        prior = unpack(
            db.execute("select model from frames where id=1 and day=0").fetchone()[0]
        )
        for day, frame, blob, stats in db.execute(
            "SELECT day,model,log,stats FROM frames JOIN decisions USING(id,day) WHERE id=1 AND day>0 ORDER BY day"
        ):
            w = unpack(frame)
            log = unpack(blob)
            count["完整日"] += 1
            require(day == count["完整日"] == w["day"], "日期")
            before = len(issues)
            today = Counter()
            flags = Counter()
            people = w["people"]
            report = json.loads(stats)
            require(
                report["gini"]
                == engine.gini(max(0, engine.net_worth(w, p)) for p in people),
                "基尼重算",
            )
            require(
                report["happy"] == round(mean(p["welfare"] for p in people), 1),
                "幸福重算",
            )
            policies = w["regimes"]
            financial = {p["id"]: p["start"] for p in people}
            financial[None] = prior["fund"]
            individual = defaultdict(list)
            require(financial[None] == w["fiscalOpen"], "公共余额跨日")
            for index, (payer, payee, amount, kind) in enumerate(w["ledger"], 1):
                require(
                    amount > 0 and financial[payer] >= amount and payer != payee,
                    "转账前提",
                    index,
                )
                if kind == "保障筹资":
                    require(
                        amount == min(16, max(0, financial[payer] - 100) // 5),
                        "筹资计算",
                        index,
                    )
                financial[payer] -= amount
                financial[payee] += amount
                individual[payer].append([kind, -amount])
                individual[payee].append([kind, amount])
                ledger.writerow(
                    [
                        day,
                        index,
                        payer,
                        payee,
                        amount,
                        kind,
                        financial[payer],
                        financial[payee],
                    ]
                )
                count["转账"] += 1
                if kind in ("保障筹资", "基本保障", "累进附加税", "公共返还"):
                    count[kind + "笔数"] += 1
                    count[kind + "金额"] += amount
                if kind == "技能课" and "reform" in policies:
                    count["改革后收费课"] += 1
                    count["改革后收费课支出"] += amount
            require(financial[None] == w["fund"], "财政余额")
            require(sum(financial.values()) == 10000, "总额", sum(financial.values()))
            a = w["foodAudit"]
            require(
                a["opening"] + a["made"]
                == a["closing"] + a["issued"] + a["discarded"] + a["retired"],
                "食材守恒",
            )
            count["食材生产"] += a["made"]
            count["食材报损"] += a["discarded"]
            count["实际订单缺口"] += (
                w["market"]["demand"] - w["market"]["sold"] - w["market"]["ownUse"]
            )
            for name, row in w["industry"].items():
                sectors[name].update(row)
                if name != "农业":
                    require(
                        row["supply"] == row["private"] + row["public"] + row["unused"],
                        "行业守恒",
                        name,
                    )
                    if not row["supply"]:
                        count["无供应时段"] += 1
                        if w["fillRates"][name] > prior.get("fillRates", {}).get(
                            name, 0.5
                        ):
                            count["无供应却上调成交预期"] += 1
            active = {p["name"] for p in policies.values()} & shocks.MAJOR
            shock = w.get("shock") or {}
            if shock.get("name") in shocks.MAJOR:
                active.add(shock["name"])
            if any(p.get("exposure") or p.get("sick_until", 0) >= day for p in people):
                active.add("社区疫情")
            require(len(active) <= 1, "重大灾害叠加", sorted(active))
            if shock.get("name") in shocks.MAJOR and shock["start"] == day:
                require(
                    day > max(prior.get("majorEnds", {}).values(), default=-60) + 60,
                    "重大灾害冷却",
                )
            choices = {
                (e["actor"], e["slot"]): e
                for e in w["evidence"]
                if e["kind"] == "choice"
            }
            require(len(choices) == len(log), "窗口数")
            for key, row in log.items():
                _, _, actor, slot = key.split("/")
                selected = choices[int(actor), slot]
                require(
                    selected["pick"] == row["result"][0] and row["status"] == "valid",
                    "选项与结算",
                    key,
                )
                facts = json.loads(row["messages"][1]["content"])
                bulletin = facts.get("生效中规则", {})
                notes = []
                margin, best = None, None
                group = groups[routes[int(actor)]]
                require(row["route"] == routes[int(actor)], "模型路由", key)
                group[slot] += 1
                today[slot] += 1
                count[slot] += 1
                if "免费课程" in bulletin.get("教育与再分配改革", {}).get("规则", ""):
                    notes.append("免费承诺无入口")
                    if "技能课" in facts.get("服务价格", {}):
                        count["免费承诺却标收费"] += 1
                if w.get("retired") and "淘汰旧岗位" in bulletin.get(
                    "技术扩散", {}
                ).get("规则", ""):
                    notes.append("淘汰后公告未更新")
                if (
                    "reform" in policies
                    and "教育与再分配改革" in bulletin
                    and "100币" not in bulletin["教育与再分配改革"]["规则"]
                ):
                    notes.append("未明示筹资门槛")
                if slot == "market" and "demand" in shock.get("effects", {}):
                    notes.append(shock["name"] + "无独立模型约束")
                if slot == "work":
                    jobs = [
                        q
                        for q in facts["选项"]
                        if row["mapping"][q["编号"]].startswith("job")
                    ]
                    if selected["pick"].startswith("job"):
                        group["直接自营"] += 1
                        target = next(
                            q
                            for q in jobs
                            if row["mapping"][q["编号"]] == selected["pick"]
                        )
                        margin = target["按历史成交率估算每批毛利"]
                        best = max(q["按历史成交率估算每批毛利"] for q in jobs)
                        if margin < 0:
                            count["预期亏损仍选"] += 1
                            group["预期亏损仍选"] += 1
                            if best > 0:
                                count["有正预期替代仍选负"] += 1
                                group["有正预期替代仍选负"] += 1
                flags.update(notes)
                decisions.writerow(
                    [
                        key,
                        row["route"],
                        selected["pick"],
                        row["answerNumber"],
                        ",".join(selected.get("技术未执行", [])),
                        "|".join(notes),
                        margin,
                        best,
                        row["receipt"].get("加购结果"),
                        row["receipt"].get("订单缺口"),
                    ]
                )
            count.update(flags)
            for p in people:
                i = p["id"]
                prev = prior["people"][i]
                count["居民日"] += 1
                require(
                    financial[i] == p["cash"]
                    and individual[i] == p["balance"]
                    and p["start"] == prev["cash"],
                    "个人账",
                    i,
                )
                require(
                    p["plan"][0][0] == 0
                    and p["plan"][-1][1] == 1440
                    and all(x[1] == y[0] for x, y in zip(p["plan"], p["plan"][1:])),
                    "日程连续",
                    i,
                )
                durations = Counter()
                leisure = p.get("leisure40") or {}
                for start, end, title, site, category in p["plan"]:
                    own = (
                        leisure.get("start") == start and leisure.get("choice") == title
                    )
                    blocks.writerow(
                        [day, i, start, end, title, site, category, int(own)]
                    )
                    require(
                        end > start and not (start % 5 or end % 5), "时间块", i, start
                    )
                    durations[category] += end - start
                    count["时间块"] += 1
                require(
                    durations == Counter(p["minutes"])
                    and sum(durations.values()) == 1440,
                    "日程分类",
                    i,
                )
                require(not p["sick"] or not durations["工作"], "病休开工", i)
                require(
                    prev["saved_food"]
                    + 3 * p["food"]
                    - p["local_meals"]
                    + p.get("meal_received", 0)
                    - p.get("meal_given", 0)
                    == p["saved_food"],
                    "口粮",
                    i,
                )
                work = choices.get((i, "work"), {})
                shop = choices.get((i, "market"), {})
                record = classify(p, prev, day, work, shop, people)
                record["模型"] = routes[i]
                record["净资产"] = engine.net_worth(w, p)
                group = groups[routes[i]]
                group["居民日"] += 1
                group["零餐"] += int(not p["meals"])
                group["零餐且基础工时可赶上"] += int(
                    not p["meals"] and record["基础工时可赶上晚市"]
                )
                group["零餐且有选项未申请"] += int(
                    not p["meals"] and record["晚市"] in ("可购未选", "可自取未选")
                )
                group["睡眠不足6小时"] += int(durations["睡眠"] < 360)
                group["实际工作分钟"] += durations["工作"]
                group["幸福十分之一"] += round(p["welfare"] * 10)
                group["转岗培训分钟"] += sum(
                    b - a for a, b, title, *_ in p["plan"] if title == "转岗培训"
                )
                if people_out is None:
                    people_out = writer("居民日", record.keys())
                people_out.writerow(record.values())
                if p["meals"] == 0:
                    today["zero"] += 1
                    reasons[record["晚市"]] += 1
                    count["零餐且基础工时可赶上"] += record["基础工时可赶上晚市"]
                count["连续零餐峰值"] = max(count["连续零餐峰值"], p["fastDays"])
                count["睡眠不足6小时"] += int(durations["睡眠"] < 360)
                count["超基础工时"] += int(record["超基础分钟"] > 0)
                today["late"] += record["基础工时可赶上晚市"]
                if work.get("pick") == "seek":
                    count["求职"] += 1
                    count["求职当天无发布"] += int(not sum(q["posted"] for q in people))
                if p.get("leisure40") and p["leisure40"]["choice"] == "自学":
                    statuses[str(p["leisure40"]["minutes"])] += 1
            count["基础工时可赶上"] += today["late"]
            days.writerow(
                [
                    day,
                    len(people),
                    today["work"],
                    today["market"],
                    today["social"],
                    today["zero"],
                    today["late"],
                    w["fund"],
                    a["made"],
                    a["discarded"],
                    len(issues) - before,
                    report["gini"],
                    report["happy"],
                    report["shock"],
                    "|".join(p["name"] for p in policies.values()),
                ]
            )
            prior = w
    result = {
        "counts": count,
        "zero": reasons,
        "selfStudyMinutes": statuses,
        "industry": sectors,
        "models": groups,
        "issues": issues,
    }
    (OUT / "census.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), "utf8"
    )
    print(count, reasons, statuses, "异常", len(issues), issues[:5])
    if (
        issues
        or count["完整日"] != 513
        or count["居民日"] != 51300
        or sum(n for k, n in count.items() if k.startswith("请求/")) != CONTROL["calls"]
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
