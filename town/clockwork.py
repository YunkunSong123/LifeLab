"""Five-minute clock. Run from a settled day boundary to a requested instant."""

import random

from . import branches, economy, household, resilience, schedule, structure
from . import engine as sim
from . import institutions as inst
from .shocks import effect

DAY = 1440
FREE = ("休闲", "学习", "社交")
SERVINGS_PER_UNIT = economy.SERVINGS_PER_UNIT
SOCIAL = (1080, 1230)


def choose(p, t, title, reason, kind="常规"):
    p["decisions"].append([t, title, reason, kind])


def start(p, t, duration, title, category, site=4):
    end = t + duration
    if duration <= 0 or t % 5 or duration % 5 or p["busy"] != t:
        raise ValueError("活动时段冲突")
    p["busy"] = min(DAY, end)
    p["plan"].append([t, p["busy"], title, site, category])
    if category == "睡眠":
        p["sleep_left"] = max(0, end - DAY)
    elif end > DAY:
        raise ValueError("活动超过午夜")


def episode(p, t, stages):
    p["queue"] = stages[1:]
    start(p, t, *stages[0])


def produce(w, p, r):
    if p.get("displaced") and not p.get("returned"):
        p["returned"] = w["day"]
        sim.note(
            w,
            p,
            f"完成新班次，转岗为{p['job']}，等待 {w['day'] - p['displaced']} 天",
            "转岗",
        )
    owner = w["people"][p["worker"]] if p["worker"] is not None else p
    normal = sim.HOURS[owner["work"] // 3]
    made = max(r.choices([0, 1, 2, 3], weights=[1, 3, 4, 1], k=1 + p["compute"]))
    made += (
        int(owner["tool"] > 0)
        + int(owner.get("upgraded", False))
        + int(owner.get("lines", 0) > 0)
    )
    family = owner["work"] // 3
    made += int(r.random() < min(0.35, economy.proficiency(p, family) * 0.012))
    debt_penalty = 0 if w["cfg"].get("survival26") else min(0.45, p["debt"] / 2400)
    efficiency = 1 - debt_penalty - 0.1 * (p["energy"] < 15)
    efficiency *= 1 - 0.2 * p.get("health_load", 0)
    base = made * p["minutes"]["工作"] / (60 * normal) * efficiency
    output = effect(w, "output", 1)
    if w["cfg"].get("crisis29") and output < 1:
        from .industry import SECTORS

        if SECTORS[owner["work"]] in ("农业", "医疗"):
            output = 0.85
    p["units"] = round(base * output)
    delta = p["units"] - round(base)
    if delta:
        p["reasoning"].append(f"{w['shock']['name']}影响本班产出 {delta:+} 件")
    if w["cfg"].get("civic"):
        from .industry import SECTORS

        if p.pop("techCredit", False) or p.get("assisted") == w["day"]:
            p["units"] += 1
        if SECTORS[owner["work"]] == "农业":
            p["units"] *= 4
    if "capacity26" in p:
        # Thin whole units without making every small, positive yield round to zero.
        draw = random.Random(f"{w['seed']}-{w['day']}-{p['id']}-yield").random()
        p["units"] = int(p["units"] * p["capacity26"] + draw)
        efficiency *= p["capacity26"]
    if w["cfg"].get("living27"):
        p["beforeInputs"] = p["units"]
    p["units"] = inst.inputs(w, p, owner, p["units"])
    p["units"] = economy.record_production(w, p, owner, p["units"], sim.transfer)
    economy.learn(p, 0.04 * efficiency * p["minutes"]["工作"] / (60 * normal), family)


def finish(w, p, t, r):
    if not p["plan"]:
        return
    _, _, title, _, cat = p["plan"][-1]
    if cat == "工作" and not any(x[2] == "工作" for x in p["queue"]):
        produce(w, p, r)
    if title == "转岗培训":
        p["training"] += 1
        p["last_class"] = w["day"]
    if title == "演出" and w["cfg"].get("daily40"):
        if not p.pop("show40", False) or t != 1260 or p["plan"][-1][0] != 1200:
            raise ValueError("演出未购票或观看时段不符")
        p["impulse"] += 8
    settled = False
    if w["cfg"].get("balance42") and cat in FREE and p["age"] >= 18:
        from . import leisure42

        settled = leisure42.finish(w, p, t)
    if cat == "学习" and not settled:
        gain = {"技能课": 0.2, "在校学习": 0.005}.get(title, 0.02)
        if w["cfg"].get("child_growth") and p["age"] < 18:
            gain = resilience.learning_gain(p, title, t - p["plan"][-1][0], gain)
        family = p.get("practiced") if title == "技能课" else None
        factor = p.get("capacity26", max(0.4, 1 - p["debt"] / 1200))
        economy.learn(p, gain * factor, family)
    if cat == "用餐":
        if p.get("away") or p["pantry"] > 0:
            if not p.get("away"):
                p["pantry"] -= 1
                p["local_meals"] = p.get("local_meals", 0) + 1
            p["meals"] += 1
            p["satiety"] = min(100, p["satiety"] + 45)
        else:
            p["missed_meals"] += 1
            p["reasoning"].append(f"{title}时没有余粮，未恢复饱腹度")
    if p["queue"]:
        if cat == "照护" and p.get("late_shift"):
            choose(p, t, p["job"], "照护结束，错峰履行原合同", "就业")
        if (
            cat == "照护"
            and w["cfg"].get("balance42")
            and p.get("careShift42") == t
            and p["queue"][0][1] == "早餐"
        ):
            p.update(breakfast=True, last_meal=t)
            choose(p, t, "早餐", "照护结束，出发前先安排用餐")
        start(p, t, *p["queue"].pop(0))


def physiology(p, t, *, balance42=False):
    # Integrate only elapsed time, including 5-minute segments within a quarter.
    cursor = p["accounted"]
    if cursor == t:
        return
    cat = p["plan"][-1][4]
    minutes = t - cursor
    p["accounted"] = t
    spent = p["minutes"]
    spent[cat] = spent.get(cat, 0) + minutes
    if cat in FREE and p["plan"][-1][2] not in (
        "在校学习",
        "居家学习",
        "转岗培训",
        "家庭交流",
    ):
        p["free"] += minutes
    p["pending"][cat] = p["pending"].get(cat, 0) + minutes
    if t % 15:
        return
    for k, n in p["pending"].items():
        asleep = k == "睡眠"
        rate = (
            (9 + bool(p["bed"]))
            if asleep
            else -5
            if k in ("工作", "照护", "通勤")
            else -2.5
        )
        if asleep and "capacity26" in p:
            rate *= 0.6 + 0.4 * p["capacity26"]
        if asleep and not p.get("away"):
            rate = (rate + bool(p.get("repairs"))) * p.get("sleepQuality", 1)
        if balance42 and not asleep and p["age"] >= 18:
            from . import leisure42

            # Chosen personal and paired blocks always start on a half-hour.
            if k == cat and k in FREE:
                rate = leisure42.energy_rate(p, rate)
            rate -= leisure42.mental_fatigue(p["drive"])
        if not asleep:
            rate -= p["extra_fatigue"]
        p["energy"] = sim.clip(p["energy"] + n * rate / 60)
        p["satiety"] = sim.clip(p["satiety"] - n * (1 if asleep else 5) / 60)
        p["social_need"] = sim.clip(
            p["social_need"]
            + n
            * (-40 * p.get("capacity26", 1) if k == "社交" else 0 if asleep else 2)
            / 60
        )
    p["pending"].clear()


def opening(p, t, what):
    p["offers"] += 1
    if p["busy"] == t:
        return True
    activity = p["plan"][-1][2]
    p["missed"].append([t, what, activity])
    if activity == "睡眠":
        p["inbox"].append([t, what])
    return False


def workday(w, ready, t, r, study=None, decisions=None):
    sim.employment(w, ready, r, study, decisions)
    inst.allocate(w, ready)
    for p in ready:
        if not p["hours"]:
            continue
        hours = p["hours"]
        site = p["site"]
        travel = r.choice([10, 15, 20, 30, 45]) if site != 4 else 5
        if site != 4 and effect(w, "travel"):
            changed = max(5, travel + effect(w, "travel"))
            p["reasoning"].append(
                f"{w['shock']['name']}使单程通勤从 {travel} 变为 {changed} 分钟"
            )
            travel = changed
        travel += p.get("extraCommute", 0)
        duration = hours * 60
        stages = [(travel, "通勤去程", "通勤", site)]
        if duration >= 300:
            stages.extend([(180, p["job"], "工作", site), (30, "午餐", "用餐", site)])
            duration -= 180
        stages.extend(
            [(duration, p["job"], "工作", site), (travel, "通勤返程", "通勤", 4)]
        )
        if w["cfg"].get("balance42") and p.get("careShift42"):
            if not p["breakfast"]:
                stages.insert(0, (30, "早餐", "用餐", 4))
            if (
                p["busy"] != p["careShift42"]
                or p["queue"]
                or hours > 4
                or p["busy"] + sum(part[0] for part in stages) > DAY
            ):
                raise ValueError("照护后自营班次时间冲突")
            choose(p, t, p["job"], f"预约照护结束后自营 {hours} 小时", "就业")
            p["queue"] = stages
        elif p.get("late_shift"):
            if p["queue"] or p["busy"] + sum(part[0] for part in stages) > DAY:
                raise ValueError("错峰班次时间冲突")
            p["reasoning"].append("照护结束后按原合同错峰出发")
            p["queue"] = stages
        else:
            choose(p, t, p["job"], p["reasoning"][-1] + f" · 排班 {hours} 小时", "就业")
            episode(p, t, stages)


def rest(p, t, r):
    need = 480 + min(90, p["debt"] // 2) + 30 * (p["energy"] < 25)
    duration = sim.clip(round((need + r.choice([-60, -30, 0, 30])) / 15) * 15, 240, 600)
    if p["night"]:
        duration = min(540, duration)
    choose(
        p,
        t,
        "睡眠",
        f"精力 {round(p['energy'])}，睡眠债 {p['debt']} 分钟，计划睡 {duration} 分钟",
        "作息",
    )
    start(p, t, duration, "睡眠", "睡眠")


def idle(w, p, t, r):
    if p["night"] and t == 0:
        choose(p, t, "夜间自营", "昨晚选择接夜单，白天不再排班", "就业")
        p.update(
            job="夜间自营", hours=p["night_hours"], site=4, practiced=p["work"] // 3
        )
        start(p, t, p["hours"] * 60, p["job"], "工作")
        return
    if p["night"] and t == p["night_hours"] * 60:
        rest(p, t, r)
        return
    if p["age"] >= 18 and p["care_left"] and t >= 360:
        n = p["care_left"]
        p["care_left"] = 0
        choose(p, t, "照护孩子", "今天由我负责家庭照护", "家庭")
        start(p, t, n, "照护孩子", "照护")
        return
    if t >= 1260 and not p["reviewed"]:
        p["reviewed"] = True
        p["tomorrow_night"] = bool(
            (not p.get("pilot") or p.get("nightRequest") == "夜班")
            and p["age"] >= 18
            and p["work"] is not None
            and not p["sick"]
            and (not p.get("displaced") or p.get("returned"))
            and not inst.interrupted(p)
            and not w.get("rationed")
            and p["cash"] >= economy.UNIT_COST
            and not p["tool"]
            and not p["contract"]
            and not p["care"]
            and p["debt"] < 300
            and p["energy"] >= 30
            and (p.get("nightRequest") == "夜班" or r.random() < 0.05)
        )
        if p["weekly"] and not w["cfg"].get("civic"):
            p["goal"] = (
                "储备生活费"
                if p["cash"] < 55
                else "提高技能"
                if p["skill"] < 8
                else "维持经营"
                if p["tool"]
                else "积累设备资金"
            )
        reason = f"现金变化 {p['cash'] - p['start']:+}，错过 {len(p['missed'])} 次机会 · {p['goal']}"
        choose(
            p,
            t,
            "复盘并接夜单" if p["tomorrow_night"] else "睡前复盘",
            reason,
            "周计划" if p["weekly"] else "反思",
        )
        start(p, t, 10, "睡前复盘", "生活")
        return
    if (
        t >= 1260
        and not p["tomorrow_night"]
        and (t >= p["bedtime"] or p["energy"] < 18)
    ):
        rest(p, t, r)
        return
    nap_threshold = 240 if w["cfg"].get("survival26") else 1200
    if (p["energy"] < 8 or p["debt"] >= nap_threshold) and not p["napped"] and t < 1200:
        p["napped"] = True
        choose(p, t, "补眠", "疲劳过高，暂停其他安排", "作息")
        start(p, t, 90, "睡眠", "睡眠")
        return
    if t % 30:
        start(p, t, 30 - t % 30, "短休", "休闲")
        return
    if (
        p["sick"]
        and t < 1260
        and p["breakfast"]
        and (p["satiety"] >= 43 or t - p["last_meal"] < 180)
    ):
        start(p, t, 30, "居家休养", "生活")
        return
    if not p["breakfast"] or (p["satiety"] < 43 and t - p["last_meal"] >= 180):
        title = "早餐" if not p["breakfast"] else "用餐"
        p.update(breakfast=True, last_meal=t)
        choose(p, t, title, "补充体力")
        start(p, t, 30, title, "用餐")
        return
    if 720 <= t < 960 and p["energy"] < 50 and not p["napped"] and r.random() < 0.2:
        p["napped"] = True
        choose(p, t, "午睡", "精力不足，休息半小时", "作息")
        start(p, t, 30, "睡眠", "睡眠")
        return
    if w["cfg"].get("daily40") and p.get("leisure40"):
        from . import daily40

        if daily40.schedule(p, t, choose, start):
            return
    # Open blocks end before scheduled commitments, but can overlap optional invitations.
    boundary = 540 if t < 540 else 1170 if t < 1170 else 1260 if t < 1260 else DAY
    if t >= 1260 and not p["tomorrow_night"]:
        boundary = max(t + 30, p["bedtime"])
    duration = min(r.choice([30, 60, 90]), boundary - t, DAY - t)
    if (
        p["age"] >= 6
        and t < 1260
        and r.random() < (0.33 if p["goal"] == "提高技能" else 0.14)
    ):
        choose(p, t, "自学", "为下一次工作或课程做准备")
        start(p, t, duration, "自学", "学习")
    else:
        action = r.choice(["散步", "阅读", "发呆", "听音乐", "自由休息", "游戏"])
        choose(p, t, action, "空闲时段，放松心情")
        start(p, t, duration, action, "休闲")


def gather(w, people, t, r, decisions=None):
    if w["cfg"].get("invite39"):
        from . import invite39

        invite39.clean(w)
    available = [
        p
        for p in people
        if (
            not p["sick"] or (decisions and w["cfg"].get("social30") and p["age"] >= 18)
        )
        and not p.get("away")
        and p["age"] >= 6
        and p["meet"] is None
        and opening(p, t, "社交邀约")
    ]
    if decisions:
        decisions.social(w, available, t)
    else:
        sim.social(w, available, r)
    if t == 1230 and not decisions:
        sim.organize(w, [p for p in available if p["age"] >= 18], r)
    for p in available:
        if p["activity"] == "休息":
            continue
        name = p["activity"]
        length = 90 if name in ("电影", "露天电影", "音乐节", "戏剧") else 60
        companion = (
            w["people"][p["meet"]]["name"] if p["meet"] is not None else "社区成员"
        )
        choose(p, t, name, "与" + companion + "共同活动", "邀约")
        start(p, t, length, name, "社交", p["place"])


def midnight_sleep(p):
    return 480 + 30 * (p["debt"] >= 120)


def run(w, people, adults, until, *, study=None, decisions=None, booked_nights=()):
    day = w["day"]
    cfg = w["cfg"]
    balance42 = cfg.get("balance42", False)

    def stream(label):
        return random.Random(f"{w['seed']}-{day}-{label}")

    r = stream("schedule")
    production = stream("production")
    w["minute"] = until
    previous = w.pop("market", None)
    if cfg.get("balance43"):
        # Work choices precede today's market. Keep only the last closed auction.
        w["previousFood43"] = (
            {key: previous[key] for key in ("supply", "demand")} if previous else None
        )
    for p in people:
        if balance42:
            p.pop("careShift42", None)
            p.pop("autoStudy42", None)
            p.pop("outing42", None)
            p.pop("leisureEnergy42", None)
        p.update(
            plan=[],
            extra_fatigue=int(p["sick"]) + p.get("health_load", 0),
            queue=[],
            busy=0,
            decisions=[],
            missed=[],
            offers=0,
            windows=0,
            minutes={},
            accounted=0,
            pending={},
            free=0,
            breakfast=False,
            last_meal=-300,
            napped=False,
            reviewed=False,
            weekly=day % 7 == 0,
            night=p.get("tomorrow_night", False)
            and not inst.interrupted(p)
            and not w.get("rationed")
            and p["care"] <= 4
            and not p["sick"]
            and (not p.get("displaced") or p.get("returned") is not None)
            and p["work"] // 3 not in w.get("retired", []),
            tomorrow_night=False,
            night_hours=min(4, cfg["work_limit"]),
            care_left=p["care"] * 60,
            ordering=False,
            pilot=decisions is not None,
            balance_day=0,
            pantry=p["saved_food"],
            local_meals=0,
            meals=0,
            missed_meals=0,
            bedtime=sim.clip(
                1380 + r.choice([-60, -30, 0, 30, 60]) - min(90, p["debt"] // 120 * 30),
                1290,
                1440,
            ),
        )
        if p["age"] < 18:
            p["activity"] = "休息"
        if p["id"] in booked_nights and not p["night"] and not p["sleep_left"]:
            p["sleep_left"] = midnight_sleep(p)
            p["reasoning"].append("夜班取消，恢复午夜睡眠")
        if p["sleep_left"]:
            start(p, 0, p["sleep_left"], "睡眠", "睡眠")
    # Only wake the scheduler on a physiology boundary, activity end or event.
    due = set(range(0, until + 1, 15))
    due.add(until)
    alarm = r.choice(people) if people and r.random() < 0.25 else None
    for t in range(0, until + 1, 5):
        if t not in due:
            continue
        for p in people:
            physiology(p, t, balance42=balance42)
            if p["busy"] == t:
                finish(w, p, t, production)
        if t == DAY:
            break
        if t == 180 and alarm and alarm["busy"] > t and alarm["plan"][-1][4] == "睡眠":
            alarm["plan"][-1][1] = t
            resume = alarm["busy"] - t
            alarm["busy"] = t
            choose(alarm, t, "紧急唤醒", "住宅警报，检查后继续休息", "突发")
            episode(alarm, t, [(15, "处理警报", "生活"), (resume, "睡眠", "睡眠")])
        for p in people:
            # A decision window is available only when the current commitment permits it.
            if p["busy"] == t and p["inbox"]:
                p["reasoning"].append(f"查看 {len(p['inbox'])} 条过期通知")
                p["inbox"].clear()
            if t >= 360 and p["care_left"] and p["busy"] == t:
                idle(w, p, t, r)
            if t % 30 == 0 and p["busy"] == t:
                p["windows"] += 1
        if t == 540:
            ready = []
            shifts = schedule.promised_hours(w) if cfg.get("flex_start") else {}
            committed = set()
            if balance42 and decisions:
                for worker in adults:
                    contract = worker.get("contract")
                    if contract and contract[1] >= day:
                        committed.update((worker["id"], contract[0]))
            for p in structure.morning(w, adults, t, choose, start, sim.JOBS):
                if p["night"]:
                    continue
                if schedule.can_delay(p, shifts.get(p["id"])):
                    p["late_shift"] = shifts[p["id"]]
                    ready.append(p)
                elif (
                    balance42
                    and decisions
                    and p["id"] not in committed
                    and p.get("excused") != day
                    and 0 < p["care"] <= 4
                    and p["busy"] > t
                    and not p["queue"]
                    and p["plan"][-1][2] == "照护孩子"
                    and p["cash"] >= economy.UNIT_COST
                ):
                    # Reserve a voluntary solo shift without interrupting child care.
                    p["careShift42"] = p["busy"]
                    p["offers"] += 1
                    ready.append(p)
                elif opening(p, t, "开工与招聘"):
                    ready.append(p)
                else:
                    if not (study and study.leave and branches.preserve(w, p)):
                        p["contract"] = None
                    p["job"] = "照护中" if p["care"] else "未出勤"
            workday(w, ready, t, stream("employment"), study, decisions)
            if cfg.get("balance43"):
                for person in w["people"]:
                    person.pop("leads43", None)
            for p in people:
                if p["age"] < 18 and p["busy"] == t:
                    school = p["age"] >= 6 and not p["sick"]
                    start(
                        p,
                        t,
                        360,
                        p["job"],
                        "学习" if school else "照护",
                        3 if school and not w["school_closed"] else 4,
                    )
        if t in SOCIAL:
            for p in people:
                # Interrupt optional solo leisure when an invitation matters more.
                if (
                    p["busy"] > t
                    and p["plan"][-1][4] == "休闲"
                    and p["plan"][-1][2] != "演出"
                    and p["plan"][-1][0] < t
                    and p["social_need"] > 65
                ):
                    p["plan"][-1][1] = t
                    p["busy"] = t
                    p["impulse"] -= 1
                    p["windows"] += 1
                    p["reasoning"].append("提前结束休闲，腾出社交时间")
            gather(w, people, t, stream(t), decisions)
        if t == 1170:
            shoppers = [
                p for p in people if not p.get("away") and opening(p, t, "晚市")
            ]
            for p in shoppers:
                p["ordering"] = True
            sim.market(w, people, adults, stream("market"), study, decisions)
            if cfg.get("civic"):
                sim.consume(w, people, stream("goods"))
            elif not decisions:
                sim.consume(w, [p for p in shoppers if not p["sick"]], stream("goods"))
            for p in shoppers:
                p["pantry"] += SERVINGS_PER_UNIT * p["food"]
            if cfg.get("family_supper"):
                w["market"]["familyMeals"] = household.supper(
                    shoppers, stream("supper")
                )
            if cfg.get("social30"):
                from .social30 import settle_promises

                settle_promises(w)
            if cfg.get("crisis29"):
                from .relief29 import supper

                supper(w, shoppers, stream("relief29"))
            if cfg.get("joint_food") or w.get("other_support"):
                w["market"]["otherSupport"] = w["other_support"]
            for p in shoppers:
                if p["sick"]:
                    choose(p, t, "到家配送", "病休期间在家接收晚餐", "消费")
                    start(p, t, 30, "居家晚餐", "用餐")
                    continue
                choose(
                    p,
                    t,
                    "晚市与晚餐",
                    (
                        "领取跨日储备一份"
                        if p.get("from_reserve")
                        else "领取回收余货一份"
                        if p.get("recovered_pack")
                        else f"购得 {p['food']} 份物资"
                    )
                    + ("，报名技能课" if p["study"] else ""),
                    "消费",
                )
                stages = [(30, "晚市与晚餐", "用餐", 0)]
                if p["study"]:
                    stages.append((60, "技能课", "学习", 3))
                elif p.get("show40"):
                    stages.append((60, "演出", "休闲", 2))
                episode(p, t, stages)
        if t == 1200 and cfg["family"]:
            couples = [
                p
                for p in adults
                if p["partner"] is not None
                and not p.get("away")
                and not w["people"][p["partner"]].get("away")
                and p["busy"] == t
                and w["people"][p["partner"]]["busy"] == t
            ]
            before = len(w["people"])
            sim.families(w, couples, stream("family"))
            for baby in w["people"][before:]:
                baby["plan"] = [[t, DAY, "新生儿照护", 4, "照护"]]
                baby["minutes"] = {"照护": until - t}
            for p in couples:
                if cfg.get("balance43") and p["partner"] is not None:
                    partner = w["people"][p["partner"]]
                    sim.link(p, partner)["last"] = day
                choose(p, t, "家庭交流", "和伴侣商量生活安排", "家庭")
                start(p, t, 30, "家庭交流", "社交")
        for p in people:
            if p["busy"] == t:
                idle(w, p, t, r)
            due.add(p["busy"])
    for p in people:
        p["balance_day"] = p["cash"] - p["start"]
        if sum(p["minutes"].values()) != until:
            raise ValueError("个人时间不守恒")
        if until == DAY:
            expected = (
                p["saved_food"]
                + SERVINGS_PER_UNIT * p["food"]
                - p["local_meals"]
                + p.get("meal_received", 0)
                - p.get("meal_given", 0)
            )
            if p["pantry"] != expected or not 0 <= expected <= economy.PANTRY_CAPACITY:
                raise ValueError("个人餐食库存与购入、用餐不一致")
            p["saved_food"] = p["pantry"]
            p["debt"] = max(0, p["debt"] + 480 - p["minutes"].get("睡眠", 0))
            p["energy"] = round(p["energy"], 2)
            if p["plan"][-1][4] != "睡眠" and not p["tomorrow_night"]:
                # Sleeping at midnight starts the next day's first interval.
                p["sleep_left"] = midnight_sleep(p)
