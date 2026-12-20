"""Town-wide events have a separate seed and never inspect a resident's status."""

import random

# Changes are to constraints or probabilities. Realized welfare is not assigned.
EVENTS = [
    ("原料丰收", "利好", "生产可用原料增加，产出系数提高 30%", {"output": 1.3}),
    ("增开公交", "利好", "跨区通勤单程缩短 10 分钟，最短 5 分钟", {"travel": -10}),
    ("消费旺季", "利好", "有余钱时两档额外购买概率各增加 20 个百分点", {"demand": 0.2}),
    (
        "文化周",
        "利好",
        "社交发起概率增加 20 个百分点，双人娱乐免门票",
        {"culture": True},
    ),
    ("限电检修", "压力", "生产受限，产出系数降低 35%", {"output": 0.65}),
    ("暴雨积水", "压力", "跨区通勤单程增加 20 分钟", {"travel": 20}),
    (
        "消费低迷",
        "压力",
        "有余钱时两档额外购买概率各减少 30 个百分点",
        {"demand": -0.3},
    ),
    (
        "社区疫情",
        "压力",
        "出现输入病例。家庭、同地工作和共同活动影响后续病休，病休达到 10% 时暂停集中托育和到校。",
        {"wave": True},
    ),
    (
        "自动化替代",
        "压力",
        "柜台、配送与部分零售岗位永久退出。转岗须完成 3 次培训并匹配新工作。",
        {"automation": True},
    ),
]


# Duration is inclusive. Zero denotes a permanent institutional change.
REGIMES = {
    "innovation": (
        "技术扩散",
        "转型",
        "作坊可投资升级，同行示范会加快采用。达到扩散门槛后淘汰旧岗位。",
        0,
    ),
    "credit": (
        "信贷紧缩",
        "压力",
        "设备赊购冻结，存量贷款加速偿还。连续拖欠会触发清算。",
        18,
    ),
    "housing": (
        "住房危机",
        "压力",
        "房屋估价和核心区租金上涨，部分租户迁往外围，通勤时间增加。",
        28,
    ),
    "resources": (
        "原料断供",
        "压力",
        "有限原料按生产者分配，库存耗尽后减产，企业缩减招聘。",
        14,
    ),
    "population": (
        "劳动力外流",
        "压力",
        "部分劳动者外出务工，高龄者退休，留镇家庭接手照护，岗位竞价提高。",
        21,
    ),
    "reform": (
        "教育与再分配改革",
        "利好",
        "累进征收劳动与经营收入，增加转岗学位，开放免费课程与基本保障。",
        0,
    ),
    "merger": (
        "并购放宽",
        "转型",
        "允许有资金的企业收购经营困难的作坊，集中度上升后影响报价。",
        24,
    ),
    "boom": (
        "新能源产业兴起",
        "利好",
        "新增三种职业，公共采购启动，订单支持企业扩招。采购退出后保留职业。",
        24,
    ),
}
SCENARIOS = {"wave": EVENTS[7], "automation": EVENTS[8]}
for code, (name, kind, description, days) in REGIMES.items():
    SCENARIOS[code] = (name, kind, description, {"regime": code})


def active(w, key):
    return key in w.get("regimes", {})


COOLDOWN_DAYS = 60
MAJOR = {"原料断供", "信贷紧缩", "住房危机", "劳动力外流", "社区疫情", "限电检修"}


def dawn(w):
    day = w["day"]
    cfg = w["cfg"]
    ends = {}
    if cfg.get("crisis29"):
        ends = w.setdefault("majorEnds", {})
        # Reject contradictory imported states rather than silently cancel a disaster.
        live = set()
        for period in [*w.get("regimes", {}).values(), w.get("shock")]:
            if period and period["name"] in MAJOR:
                name = period["name"]
                ends[name] = max(ends.get(name, 0), period["end"])
                if period["end"] >= day:
                    live.add(name)
        # The input shock is one day, but the outbreak can continue for weeks.
        if any(
            p["alive"] and (p.get("exposure") or p.get("sick_until", 0) >= day)
            for p in w.get("people", ())
        ):
            ends["社区疫情"] = day
            live.add("社区疫情")
        if len(live) > 1:
            raise ValueError("快照存在多场进行中的重大灾害，请从更早的日界回放")
    w["regimes"] = {
        key: period
        for key, period in w.get("regimes", {}).items()
        if not period["end"] or period["end"] >= day
    }
    current = w.get("shock")
    forced = cfg["scenario"] != "none" and day == cfg["shock_day"]
    if current and current["end"] >= day:
        if cfg.get("crisis29") and current["name"] in MAJOR:
            return
        if not forced and cfg["event_rate"]:
            return
    w["shock"] = None
    rng = random.Random(f"{w['seed']}/town/{day}")
    if forced:
        event = SCENARIOS[cfg["scenario"]]
    elif rng.randrange(100) < cfg["event_rate"]:
        event = rng.choice(EVENTS[:7] + list(SCENARIOS.values()))
    else:
        return
    title, kind, description, effects = event
    if (
        cfg.get("crisis29")
        and title in MAJOR
        and ends
        and day <= max(ends.values()) + COOLDOWN_DAYS
    ):
        if current and current["end"] >= day:
            w["shock"] = current
        return
    key = effects.get("regime")
    if effects.get("automation") and w.get("retired"):
        return
    if effects.get("automation") and cfg.get("daily40"):
        description = "柜台、配送与部分零售岗位永久退出。完成3次转岗培训后，次日起可按常规规则求职或自营。"
    if key:
        if active(w, key):
            return
        length = REGIMES[key][3]
        if key == "reform" and cfg.get("balance43"):
            from . import policy43

            length = policy43.REFORM_DAYS
        w["regimes"][key] = dict(
            name=title, start=day, end=day + length - 1 if length else 0
        )
        if key == "boom":
            w["green_sector"] = True
    w["shock"] = dict(
        name=title,
        planned=forced,
        kind=kind,
        description=description,
        effects=effects,
        start=day,
        end=day
        if key or effects.get("wave") or effects.get("automation")
        else day + rng.randint(1, 5),
    )
    if cfg.get("crisis29") and title in MAJOR:
        ends[title] = w["regimes"][key]["end"] if key else w["shock"]["end"]


def effect(w, key, default=0):
    shock = w.get("shock")
    return shock["effects"].get(key, default) if shock else default
