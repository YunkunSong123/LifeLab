"""One self-directed free block per day and independent settlement checks."""

import json
from collections import Counter

ACTIVITIES = ("散步", "阅读", "发呆", "听音乐", "自由休息", "游戏", "自学")
DECLINE = "不指定"
OPTIONS = (*ACTIVITIES, DECLINE)
INSTRUCTION = (
    "用 leisure 选今天一项免费个人活动。下一个合适空档安排30至60分钟，"
    "自学计入学习。当天无空档则取消，也可选“不指定”。"
)


def eligible(p):
    return p["alive"] and p["age"] >= 18 and not p.get("away") and not p.get("sick")


def schedule(p, t, choose, start):
    """Called only after work, care, medication, meals and needed rest have priority."""
    request = p["leisure40"]
    title = request["choice"]
    if not title or request["start"] is not None or not eligible(p):
        return False
    # End before either social window, the market, evening review or bedtime.
    end = min([p["bedtime"], *(m for m in (1080, 1170, 1230, 1260) if t < m)])
    duration = min(60, (end - t) // 30 * 30)
    if duration < 30:
        return False
    category = "学习" if title == "自学" else "休闲"
    choose(p, t, title, "今天自主指定的活动", "个人休闲")
    start(p, t, duration, title, category)
    request.update(start=t, minutes=duration)
    return True


def audit(world, rows, log, counts, findings):
    """Check real timelines and charges against the original menus and choices."""
    day = world["day"]
    tickets = Counter()
    for payer, _, amount, reason in world["ledger"]:
        if reason == "演出":
            tickets[payer] += 1
            if amount != 5:
                findings["演出票价异常"] += 1
    for p in world["people"]:
        if not p["alive"] or p["born"] == day:
            continue
        i = p["id"]
        prefix = f"{world['seed']}/{day}/{i}/"
        offered = []
        for slot in ("work", "market"):
            key = prefix + slot
            if key not in log or key not in rows:
                continue
            obs = json.loads(log[key]["messages"][1]["content"])
            options = obs["可选顶层字段及合法值"]
            if "leisure" in options:
                offered.append(slot)
                if sorted(options["leisure"]) != sorted(OPTIONS):
                    findings["个人活动选项不全"] += 1
        request = p.get("leisure40")
        expected = next((s for s in ("work", "market") if prefix + s in rows), None)
        if not eligible(p):
            expected = None
        if (
            offered != ([expected] if expected else [])
            or (request.get("slot") if request else None) != expected
        ):
            findings["个人活动选择窗口不符"] += 1
        selected = [r for r in p["decisions"] if r[3] == "个人休闲"]
        if request:
            counts["个人活动可选"] += 1
            key = prefix + request["slot"]
            answer = rows.get(key, {}).get("extras", {}).get("leisure")
            detail = log.get(key, {}).get("receipt", {}).get("个人休闲")
            activity = answer if answer in ACTIVITIES else None
            if (
                request["choice"] != activity
                or request["declined"] != (answer == DECLINE)
                or detail
                != {"指定": answer or "未填写", "实际分钟": request["minutes"]}
            ):
                findings["个人活动回执不符"] += 1
            if activity:
                counts["个人活动指定"] += 1
            elif answer == DECLINE:
                counts["个人活动明确不指定"] += 1
            else:
                counts["个人活动未填写"] += 1
        if selected:
            counts["个人活动完成"] += 1
            t, title = selected[0][:2]
            spans = [(a, b, name, kind) for a, b, name, _, kind in p["plan"] if a == t]
            if (
                len(selected) != 1
                or not request
                or title != request["choice"]
                or request["start"] != t
                or request["minutes"] not in (30, 60)
                or t < rows[prefix + request["slot"]]["time"]
                or t + request["minutes"] > p["bedtime"]
                or spans
                != [
                    (
                        t,
                        t + request["minutes"],
                        title,
                        "学习" if title == "自学" else "休闲",
                    )
                ]
            ):
                findings["个人活动与日程不符"] += 1
        elif request and (request["start"] is not None or request["minutes"]):
            findings["个人活动缺少实际安排"] += 1
        shows = [(a, b, kind) for a, b, name, _, kind in p["plan"] if name == "演出"]
        market = log.get(prefix + "market", {}).get("receipt", {})
        ordered = market.get("加购") == "演出"
        paid = ordered and market.get("加购结果") == "成交"
        if (
            tickets[i] != int(paid)
            or shows != ([(1200, 1260, "休闲")] if paid else [])
            or p.get("show40")
            or (ordered and market.get("观看分钟") != (60 if paid else 0))
            or (
                paid
                and any(
                    a < 1260 and b > 1200 and name != "演出"
                    for a, b, name, _, _ in p["plan"]
                )
            )
        ):
            findings["演出消费与时间不符"] += 1
        if paid:
            counts["演出完整观看"] += 1
        if p.get("displaced"):
            trained = [b - a for a, b, name, _, _ in p["plan"] if name == "转岗培训"]
            if trained:
                counts["转岗培训人次"] += 1
            if (trained and trained != [120]) or p["training"] > 3:
                findings["转岗培训时长或次数异常"] += 1
            if p.get("returned") == day:
                counts["结业后首次复工"] += 1
                if p["training"] != 3 or trained or not p["minutes"].get("工作"):
                    findings["转岗复工条件不符"] += 1
