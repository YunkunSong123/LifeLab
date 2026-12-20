"""Consequences of completed voluntary activities in the balance42 study."""

from typing import NamedTuple

from . import daily40, economy, engine

AUTO_LEARNING = 0.005
AUTO_MINUTES = 60
LOAD_THRESHOLD = 8
LOAD_COST = 0.02
MAX_LOAD_COST = 0.2


class Effect(NamedTuple):
    # Energy is a rate replacing the normal waking rate. Other effects are per
    # hour for personal activities, per completed meeting for shared activities.
    energy: float
    impulse: float = 0
    learning: float = 0
    strain: float = 0
    load: float = 0


PERSONAL = {
    "散步": Effect(-3, impulse=2, strain=-0.5),
    "阅读": Effect(-3.5, learning=0.015, load=1),
    "发呆": Effect(-1, impulse=1, load=-4),
    "听音乐": Effect(-2, impulse=3),
    "自由休息": Effect(5),
    "游戏": Effect(-4, impulse=5),
    # Learning time already adds to mental load at the end of the day.
    "自学": Effect(-5, learning=0.04),
}
REPEATS = {"听音乐": (3, 2, 1), "游戏": (5, 3, 1)}

# Meeting consent and its base +4 are settled by society.settle_pair.
PAIRS = {
    **dict.fromkeys(
        ["散步", "观鸟", "看日落", "园艺", "遛狗", "照顾盆栽"], Effect(-3, impulse=1)
    ),
    **dict.fromkeys(
        ["篮球", "攀岩", "骑行", "露营", "郊游", "采摘"], Effect(-5, strain=-0.5)
    ),
    **dict.fromkeys(
        [
            "阅读",
            "拼图",
            "写日记",
            "桌游",
            "棋赛",
            "陶艺",
            "摄影",
            "木工",
            "合唱",
            "即兴剧",
            "组乐队",
        ],
        Effect(-3.5, learning=0.01),
    ),
    **dict.fromkeys(["电影", "戏剧", "音乐节", "联机游戏"], Effect(-2.5, impulse=2)),
    **dict.fromkeys(
        ["旧物交换", "志愿服务", "邻里宴", "见面交谈"], Effect(-2.5, load=-2)
    ),
}


def describe():
    return (
        "各项列每小时基准，半小时减半。连续值按同一项连续完成第1天、第2天、第3天起计。"
        "体力影响恢复与学习，通用技能越近10增量越小。精神负荷日末折半后再计劳累和恢复。"
        f"清醒时负荷超{LOAD_THRESHOLD}的每点每小时多耗精力{LOAD_COST}，最多{MAX_LOAD_COST}。"
        f"空档自动安排不领自主奖励，其中学习每小时技能基数+{AUTO_LEARNING}，每天最多{AUTO_MINUTES}分钟计入。"
    )


def describe_item(title):
    """Render alongside the shuffled activity, without a second fixed-order list."""
    if title == daily40.DECLINE:
        return "不预约，空档按日程自动安排"
    effect = PERSONAL[title]
    terms = [f"精力{effect.energy:+g}"]
    if title in REPEATS:
        rewards = "/".join(f"{gain:+g}" for gain in REPEATS[title])
        terms.append("连续心情刺激" + rewards)
    elif effect.impulse:
        terms.append(f"心情刺激{effect.impulse:+g}")
    if effect.learning:
        terms.append(f"通用技能基数{effect.learning:+g}")
    if effect.strain:
        terms.append(f"健康负担{effect.strain:+g}")
    if effect.load:
        terms.append(f"即时精神负荷{effect.load:+g}")
    if title == "自学":
        terms.append("计学习，日末精神负荷+2")
    if title == "自由休息":
        terms.append("不抵睡眠")
    return "，".join(terms)


def mental_fatigue(load):
    """Extra energy spent per waking hour, never a direct welfare adjustment."""
    return min(MAX_LOAD_COST, max(0, load - LOAD_THRESHOLD) * LOAD_COST)


def describe_pair():
    return (
        "赴约双方心情刺激+4，额外效果按活动计一次。观景散步类心情+1，运动户外类"
        "减健康负担但耗体力，阅读创作和棋类少量增技能，电影、戏剧、音乐节或联机游戏"
        "心情+2，邻里活动或交谈减压。电影、戏剧、音乐节90分钟，其余60分钟。"
    )


def _effect(p):
    start, _, title, _, category = p["plan"][-1]
    if category == "社交":
        if p.get("meet") is not None and p.get("activity") == title:
            return PAIRS.get(title)
        return None
    request = p.get("leisure40")
    if request and request["start"] == start and request["choice"] == title:
        return PERSONAL[title]
    return None


def energy_rate(p, default):
    """Apply energy as minutes elapse, never refund the default cost at the end."""
    effect = _effect(p)
    if effect is None:
        return default
    p.setdefault("leisureEnergy42", p["energy"])
    if effect.energy > 0:
        return effect.energy * p.get("capacity26", 1)
    return effect.energy


def finish(w, p, t):
    """Return True when this block has its own settlement instead of a generic lesson."""
    start, end, title, _, category = p["plan"][-1]
    effect = _effect(p)
    minutes = end - start
    capacity = p.get("capacity26", 1)
    if effect is None:
        if category != "学习" or title != "自学":
            return False
        # Unchosen self-study is distinct from the once-daily selected block.
        # Fragmenting a long gap into many short ones cannot multiply the gain.
        if end != t:
            raise ValueError("自学尚未结束")
        used = p.get("autoStudy42", 0)
        credited = min(minutes, AUTO_MINUTES - used)
        if credited > 0:
            economy.learn(p, AUTO_LEARNING * capacity * credited / 60)
            p["autoStudy42"] = used + credited
        return True

    shared = category == "社交"
    if (
        end != t
        or minutes not in ((60, 90) if shared else (30, 60))
        or (not shared and p["leisure40"]["minutes"] != minutes)
        or (shared and "outing42" in p)
        or (not shared and "effects" in p["leisure40"])
    ):
        raise ValueError("休闲活动时长异常或重复结算")

    scale = 1 if shared else minutes / 60
    impulse = effect.impulse
    detail = {}
    if not shared and title in REPEATS:
        last, prior, streak = p.get("repeat42", (None, None, 0))
        streak = streak + 1 if last == w["day"] - 1 and prior == title else 1
        p["repeat42"] = [w["day"], title, streak]
        impulse = REPEATS[title][min(streak, 3) - 1]
        detail["连续天数"] = streak

    general = p["general"]
    strain = p.get("strain", 0)
    load = p["drive"]
    if effect.learning:
        economy.learn(p, effect.learning * scale * capacity)
    if effect.strain:
        p["strain"] = max(0, strain + effect.strain * scale)
    p["impulse"] += impulse * scale
    p["drive"] = engine.clip(load + effect.load * scale, -100, 100)
    detail.update(
        精力变化=round(p["energy"] - p.pop("leisureEnergy42", p["energy"]), 3),
        心情刺激=impulse * scale,
        通用技能增量=round(p["general"] - general, 6),
        健康负担变化=p.get("strain", 0) - strain,
        精神负荷变化=round(p["drive"] - load, 3),
    )
    if shared:
        p["outing42"] = {"活动": title, "分钟": minutes, "额外效果": detail}
    else:
        p["leisure40"]["effects"] = detail
    return True
