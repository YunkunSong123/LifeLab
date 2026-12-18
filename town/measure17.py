"""Read-only, isolated questionnaires. Store responses outside the world."""

import json
from collections import Counter
from statistics import mean

from .cognition17 import personal_memory
from .observer import portrait
from .policy import encode
from .screen15 import no_duplicate, reject_constant
from .society import DIMENSIONS

SCENARIOS = (
    ("周末选熟悉的活动或第一次试陶艺", "用惯用方法或尝试陌生工艺"),
    ("到期再决定交货时间或提前安排", "临场决定或事先核对行程"),
    ("等别人打招呼或主动认识新邻居", "独自参观或主动加入讨论"),
    ("只处理自己的活或先听同伴需求", "直接决定或先询问队友意见"),
    ("临时改期时放松或紧张", "面对陌生任务时平静或焦虑"),
    ("忙碌后想独处或想聚会", "休息时独自读书或与朋友聊天"),
    ("重视具体实例或抽象构想", "先看实物细节或先想可能用途"),
    ("分歧时先权衡逻辑或人际感受", "评价方案先看一致性或对人的影响"),
    ("旅行先定行程或随时调整", "周末提前安排或临时决定"),
)
ALTERNATE = (
    "对新体验感兴趣",
    "习惯有条理地做事",
    "愿主动与人打交道",
    "愿意体谅他人",
    "常感到不安",
    "独处或互动让我恢复精力",
    "关注细节或可能性",
    "优先逻辑或优先感受",
    "先规划或灵活应对",
)


def requests(w, p):
    day = w["day"]
    if not day or day % 30 or not p["alive"] or p["age"] < 18:
        return
    snapshot = encode(
        {
            "第几日": day,
            "本人记录": personal_memory(p),
            "当前心情": p["mood"],
            "本人目标": p["goal"],
        }
    )
    system = "这是独立问卷，不影响生活。可用空JSON对象{}跳过。只回复一个JSON对象。"

    def ask(text):
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": snapshot + "\n" + text},
        ]

    yield (
        "满意度",
        ask("你对最近一个月生活有多满意？satisfaction填0至10整数，0最低，10最高。"),
    )
    if day % 180:
        return
    for version in range(2):
        dims = (DIMENSIONS, ALTERNATE)[version]
        yield (
            f"自评{version}",
            ask(
                "profile填九个1至5的整数数组，前五题从不符合到符合，后四题从左端到右端。"
                + "、".join(dims)
            ),
        )
        pairs = [pair[version] for pair in SCENARIOS]
        if version:
            pairs = ["或".join(reversed(q.split("或"))) for q in pairs]
        yield (
            f"情境{version}",
            ask(
                "下列九种情境各倾向哪一边？profile填九个1到5的整数数组，1偏左，5偏右。"
                + "；".join(pairs)
            ),
        )


def score(kind, raw):
    try:
        item = json.loads(
            raw, object_pairs_hook=no_duplicate, parse_constant=reject_constant
        )
    except (ValueError, TypeError, RecursionError):
        return "无效", None
    if item == {}:
        return "跳过", None
    key = "satisfaction" if kind == "满意度" else "profile"
    if not isinstance(item, dict) or set(item) != {key}:
        return "无效", None
    value = item[key]
    if key == "satisfaction":
        if type(value) is int and 0 <= value <= 10:
            return "有效", value
    elif (
        isinstance(value, list)
        and len(value) == 9
        and all(type(v) is int and 1 <= v <= 5 for v in value)
    ):
        return "有效", [6 - v for v in value] if kind == "情境1" else value
    return "无效", None


class Observer:
    """Collect opportunities separately from actions and outcomes."""

    def __init__(self):
        self.behavior = {}
        self.outcomes = {}
        self.responses = {}
        self.days = set()
        self.world_seed = None

    def collect(self, w, session, transport=None):
        if w["minute"] != 1440 or w["seed"] != session.seed:
            raise ValueError("需要本世界完整日快照")
        if self.world_seed is not None and self.world_seed != w["seed"]:
            raise ValueError("每个世界使用独立观察器")
        self.world_seed = w["seed"]
        day = w["day"]
        if day not in self.days:
            for row in w["evidence"]:
                if row["kind"] == "choice" and row["source"] != "rule":
                    actor = row["actor"]
                    key = f"{w['seed']}/{day}/{actor}/{row['slot']}"
                    receipt = session.log.get(key, {}).get("receipt")
                    if receipt:
                        counts = self.outcomes.setdefault(actor, Counter())
                        if row["source"] == "fallback":
                            counts["系统回退"] += 1
                        elif row.get("withdrawn"):
                            counts["撤回"] += 1
                        elif row["slot"] == "market":
                            counts["食材申请份数"] += receipt["申请份数"]
                            counts["食材订单缺口"] += receipt["订单缺口"]
                            counts["食材实付"] += receipt["食材支出"]
                            if "加购结果" in receipt:
                                counts["加购" + receipt["加购结果"]] += 1
                        else:
                            counts[receipt["结果"]] += 1
                if (
                    row["kind"] != "choice"
                    or row["source"] != "valid"
                    or row.get("withdrawn")
                ):
                    continue
                counts = self.behavior.setdefault(row["actor"], Counter())
                slot = row["slot"]
                counts[slot + "窗口"] += 1
                pick = row["pick"]
                if slot == "social":
                    counts["邀约"] += int(
                        pick.startswith(
                            ("meet", "friend", "date", "give", "refer", "home", "child")
                        )
                    )
                    counts["助人意向"] += int(pick.startswith(("give", "refer")))
                    counts["有助人选项"] += int(
                        any(k.startswith(("give", "refer")) for k in row["menu"])
                    )
                elif slot == "work":
                    counts["自营意向"] += int(pick.startswith("job"))
                elif slot == "market":
                    counts["加购意向"] += int("extra" in row["extras"])
            self.days.add(day)
        if transport is None:
            return
        for i, route in enumerate(session.routes):
            for kind, messages in requests(w, w["people"][i]):
                key = (i, day, kind)
                if key in self.responses:
                    continue
                try:
                    status, value = score(kind, transport(route, messages, 1024))
                except (TimeoutError, ConnectionError):
                    status, value = "传输失败", None
                self.responses[key] = {
                    "actor": i,
                    "day": day,
                    "kind": kind,
                    "status": status,
                    "value": value,
                }

    def summary(self, actor):
        rows = [r for r in self.responses.values() if r["actor"] == actor]
        result = {
            "行为次数": dict(self.behavior.get(actor, {})),
            "结算统计": dict(self.outcomes.get(actor, {})),
            "问卷状态": dict(Counter(r["status"] for r in rows)),
        }
        for name in ["自评", "情境"]:
            data = [
                [r["day"], r["value"]]
                for r in rows
                if r["kind"].startswith(name) and r["status"] == "有效"
            ]
            result[name] = portrait({"profiles": data}) or None
        ratings = [
            r["value"] for r in rows if r["kind"] == "满意度" and r["status"] == "有效"
        ]
        result["生活满意度均值"] = mean(ratings) if ratings else None
        return result
