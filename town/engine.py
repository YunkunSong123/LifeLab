"""Offline economy. Classification reads contracts after settlement, never assigns jobs."""

import math
import random
from statistics import mean, median

from . import branches, economy, household, resilience, schedule, structure
from . import institutions as inst
from .shocks import active, dawn, effect

JOBS = [
    "店员 前台 场馆管理员",
    "烘焙师 机修工 裁缝",
    "快递员 搬运工 跑腿员",
    "插画师 译者 剪辑师",
    "经纪人 销售 策展人",
    "乐手 演员 喜剧演员",
    "果农 养蜂人 花农",
    "托育员 陪护员 课后教师",
    "程序员 设计师 研究助理",
    "摊主 咖啡师 书店主",
    "摄影师 播客主 游戏作者",
    "工匠 司机 厨师",
    "光伏安装员 储能技师 电网调度员",
]
JOBS = [j for family in JOBS for j in family.split()]
HOURS = [8, 7, 6, 6, 7, 5, 7, 7, 6, 8, 5, 7, 6]
WORKSITE = [0, 1, 0, 7, 5, 1, 6, 4, 3, 0, 7, 5, 1]
ACTS = "散步 观鸟 看日落 阅读 拼图 写日记 篮球 攀岩 骑行 桌游 棋赛 联机游戏 电影 戏剧 音乐节 陶艺 摄影 木工 合唱 即兴剧 组乐队 露营 郊游 采摘 园艺 遛狗 照顾盆栽 旧物交换 志愿服务 邻里宴".split()
SITES = "车站街 旧厂房 河岸公园 大学坡 居民巷 商务区 山脚村 云端社区".split()
LEISURE = [2, 3, 3, 7, 1, 1, 1, 6, 4, 0]
NAMES = "林 沈 何 陈 夏 方 苏 许 姜 闻 陆 唐 叶 周 白 蒋".split()
GIVEN = "小满 云舟 知夏 江宁 一苇 清和 时雨 之遥 阿禾 初晴 星野 南风 远山 如安 秋实 予安 思源 沐阳 月白 子墨".split()
DEFAULTS = dict(
    hiring=True,
    compute="off",
    inherit=True,
    referral=True,
    open_clubs=False,
    family=True,
    year=360,
    tax=0,
    care=5,
    term=14,
    work_limit=10,
    event_rate=7,
    scenario="none",
    shock_day=31,
    seats=4,
    sick_pay=0,
    public_care=False,
    flex_start=False,
    joint_food=False,
    recover_food=False,
    family_supper=False,
    coordinate_care=False,
    rotate_care=False,
    guarantee=0,
    learning=False,
    capital=140,
)
TOOL_LIFE = 120


def clip(x, low=0, high=100):
    return max(low, min(high, x))


def resident(i, born, parents=None):
    return dict(
        id=i,
        name=NAMES[i % len(NAMES)]
        + GIVEN[(i // len(NAMES) + i * 3) % len(GIVEN)]
        + (str(i // 320) if i >= 320 else ""),
        born=born,
        parents=parents or [],
        kids=[],
        partner=None,
        dates={},
        since=None,
        expect=None,
        cash=100 if parents is None else 0,
        tool=0,
        basis=0,
        purchases=[],
        reasoning=[],
        spending=0,
        skilllog=[],
        circles={},
        debate=[],
        skill=0,
        specialty=[0.0] * len(HOURS),
        general=0.0,
        labor_days=[],
        last_shop=None,
        last_shop_day=0,
        solo_net=None,
        input_cost=0,
        stock=0,
        traits=[50] * 5,
        work=None,
        links={},
        identity=0,
        belief=None,
        signals=[],
        group={},
        role="待观察",
        job="未选择",
        history=[],
        career=[],
        mood=0,
        drive=0,
        energy=100,
        welfare=80,
        parts=[80] * 6,
        period=[],
        diary=[],
        plan=[],
        balance=[],
        chat=[],
        start=100 if parents is None else 0,
        alive=True,
        ref=None,
        loss=0,
        contract=None,
        goal="维持生活",
        satiety=80,
        saved_food=2 if parents is None else 0,
        social_need=30,
        debt=0,
        sleep_left=420,
        night=False,
        decisions=[],
        inbox=[],
        missed=[],
        minutes={},
        coop=None,
        age=22 if parents is None else 0,
    )


def create(size=100, seed=42, settings=None):
    """New towns use shared settlement. Historical protocols call legacy explicitly."""
    return legacy(size, seed, {"civic": True, **(settings or {})})


def legacy(size=100, seed=42, settings=None):
    cfg = {**DEFAULTS, **(settings or {})}
    return dict(
        day=0,
        seed=seed,
        cfg=cfg,
        people=[resident(i, -22 * cfg["year"]) for i in range(size)],
        fund=0,
        total=size * 100,
        events=[],
        price=9,
        history=[],
        ledger=[],
        deaths=0,
        initial=size,
    )


def note(w, p, text, category="生活", other=None, public=True):
    row = [w["day"], p["id"], category, text, None if other is None else other["id"]]
    if public:
        w["events"].append(row)
    p["diary"] = (p["diary"] + [row])[-14:]


def transfer(w, a, b, amount, why):
    if amount < 0 or amount > (a["cash"] if a is not None else w["fund"]):
        raise ValueError("insufficient funds: " + why)
    if not amount:
        return
    if a is not None:
        a["cash"] -= amount
        a["balance"].append([why, -amount])
    else:
        w["fund"] -= amount
    if b is not None:
        b["cash"] += amount
        b["balance"].append([why, amount])
    else:
        w["fund"] += amount
    w["ledger"].append([a["id"] if a else None, b["id"] if b else None, amount, why])


def link(p, q):
    return p["links"].setdefault(
        str(q["id"]), dict(f=0, l=50, t=50, d=0, count=0, last=0, friend=False)
    )


def friends(w, p):
    return [
        int(k)
        for k, v in p["links"].items()
        if v["friend"]
        and w["people"][int(k)]["alive"]
        and w["people"][int(k)]["links"].get(str(p["id"]), {}).get("friend")
    ]


def event(w, p, q, kind, positive=True):
    edge = link(p, q)
    edge["f"] = min(100, edge["f"] + 4)
    if kind == "work":
        return
    edge["last"] = w["day"]
    edge["count"] += 1
    edge["l"] = clip(edge["l"] + (8 if positive else -5))
    edge["t"] = clip(edge["t"] + (2 if positive else -4))
    edge["d"] = clip(edge["d"] + (-3 if positive else 8))
    edge["friend"] = (
        edge["count"] >= 2 and edge["l"] >= 60 and edge["t"] >= 50 and edge["d"] < 20
    )


def fund_food(w, guardian, child):
    # A dependent's food budget is a balance, not a recurring cash grant.
    if child["saved_food"] >= economy.SERVINGS_PER_UNIT:
        return
    shortfall = max(0, w["price"] - child["cash"])
    reserve = 2 if w["cfg"].get("balance43") else 0
    transfer(w, guardian, child, min(max(0, guardian["cash"] - reserve), shortfall), "抚养")


def money(w, people, r):
    # Rent, fees and tool purchases fund the next day's common dividend.
    adults = [p for p in people if p["age"] >= 18]
    absent = sum(p.get("sick", False) for p in adults)
    benefit = min(w["cfg"]["sick_pay"], w["fund"] // max(1, absent))
    supplement = 0
    if w["cfg"].get("crisis29") and absent:
        cases = sum(p["sick"] and p.get("sick_until", 0) >= w["day"] for p in adults)
        if cases:
            available = max(0, w["fund"] - w.get("subsidy", 0) - benefit * absent)
            supplement = min(max(0, w["price"] - benefit), available // cases)
    for p in adults:
        p["support"] = benefit if p.get("sick") else 0
        if supplement and p["sick"] and p.get("sick_until", 0) >= w["day"]:
            p["support"] += supplement
        transfer(w, None, p, p["support"], "病休补助")
    if w["cfg"].get("balance43"):
        from .policy43 import liquidity_levy

        for p in adults:
            charge = liquidity_levy(p["cash"])
            transfer(w, p, None, charge, "高额结余调节")
    dividend = max(0, w["fund"] - w.get("subsidy", 0)) // max(1, len(adults))
    # A common, revenue-limited transfer. Remaining revenue is distributed equally.
    guarantee = max(w["cfg"]["guarantee"], 8 if active(w, "reform") else 0)
    if guarantee:
        if w["cfg"].get("balance43"):
            from .policy43 import levy as calculate_levy
        else:
            from .policy42 import levy as calculate_levy

        for p in adults:
            levy = calculate_levy(p["cash"], guarantee)
            transfer(w, p, None, levy, "保障筹资")
        dividend = max(0, w["fund"] - w.get("subsidy", 0)) // max(1, len(adults))
    if w["cfg"].get("civic"):
        # Reserve at most four coins per adult for service contracts before distributing the rest.
        dividend = max(min(guarantee, dividend), dividend - 4)
    floor = min(dividend, guarantee)
    if floor:
        for p in adults:
            transfer(w, None, p, floor, "基本保障")
        dividend -= floor
    if w["cfg"].get("living27"):
        from . import living27

        living27.distribute(w, adults)
        dividend = 0
    for p in adults:
        transfer(w, None, p, dividend, "公共返还")
        p.update(
            worker=None,
            staff=[],
            job="自营",
            hours=0,
            paid=0,
            sales=0,
            care=0,
            units=0,
            site=0,
            food=0,
            compute=0,
            impulse=0,
            activity="休息",
            place=4,
            fee=0,
            meet=None,
        )
        if p["tool"]:
            p["tool"] -= 1
            if w["cfg"].get("balance43"):
                from . import policy43

                p["cashLow43"] = p.get("cashLow43", 0) + 1 if p["cash"] < 12 else 0
                if not p["tool"]:
                    if p.get("loan", 0):
                        inst.close(w, p, note, "设备到期仍有未清设备款")
                    else:
                        inst.retire(w, p, note)
                elif (
                    p["cashLow43"] >= policy43.CASH_LOW_DAYS
                    or p["loss"] >= policy43.LOSS_DAYS
                ):
                    inst.close(w, p, note, "现金持续不足或连续亏损")
            elif not p["tool"] or p["cash"] < 12 or p["loss"] >= 6:
                inst.close(w, p, note, "设备到期、现金不足或持续亏损")
    blocks = []
    children = []
    growth = w["cfg"].get("child_growth")
    if w["cfg"].get("joint_food"):
        w["other_support"] = 0
    w["care_moved"] = 0
    for kid in people:
        if kid["age"] >= 18:
            continue
        kid.update(
            job="在校学习" if kid["age"] >= 6 else "幼年照护",
            hours=0,
            site=3,
            care=0,
            food=0,
            compute=0,
            impulse=0,
            activity="阅读",
            place=4,
            meet=None,
            paid=0,
            sales=0,
            units=0,
            fee=0,
            worker=None,
            staff=[],
        )
        guardians = [w["people"][j] for j in kid["parents"] if w["people"][j]["alive"]]
        if not guardians and adults:
            guardians = [r.choice(adults)]
            kid["parents"].append(guardians[0]["id"])
            guardians[0]["kids"].append(kid["id"])
        if guardians:
            g = r.choice([g for g in guardians if not g.get("away")] or guardians)
            if w["cfg"].get("civic"):
                local = [x for x in guardians if not x.get("away")]
                willing = [x for x in local if x.get("careChoice") == "承担"]
                rotation = [x for x in local if x.get("careChoice") == "轮换"]
                if willing or rotation:
                    g = min(
                        willing or rotation,
                        key=lambda x: sum(x.get("care_week", [])) + x["care"],
                    )
            before = g["care"]
            if w.get("school_closed") or kid.get("sick"):
                g["care"] = min(8, g["care"] + (4 if kid["age"] < 12 else 2))
            elif kid["age"] < 6 and w["cfg"]["public_care"]:
                kid["job"] = "公共托育"
                if growth:
                    kid["care_kind"] = "公共托育"
            elif kid["age"] < 6 and w["slots"] > 0 and g["cash"] >= 25:
                transfer(w, g, None, 8, "托育")
                if growth:
                    kid.update(job="付费托育", care_kind="付费托育")
                w["slots"] -= 1
            else:
                g["care"] = min(8, g["care"] + (4 if kid["age"] < 6 else 1))
            shared = (
                w["cfg"].get("civic")
                and len(guardians) > 1
                and (
                    not w["cfg"].get("social30")
                    or (
                        len(guardians) == 2
                        and guardians[0]["partner"] == guardians[1]["id"]
                        and guardians[1]["partner"] == guardians[0]["id"]
                    )
                )
                and all(
                    x.get("together") and x.get("budgetChoice") == "共同"
                    for x in guardians
                )
            )
            if shared:
                w.setdefault("other_support", 0)
            if w["cfg"].get("joint_food") or shared:
                household.contribute(w, g, guardians, kid, transfer)
            else:
                fund_food(w, g, kid)
            if g["care"] > before:
                blocks.append((g, guardians, g["care"] - before))
                if growth:
                    children.append(kid)
                    kid.update(
                        guardian_hours=g["care"] - before,
                        care_provider=g["id"],
                        care_kind="家庭照护",
                    )
    if w["cfg"].get("coordinate_care") or w["cfg"].get("rotate_care"):
        w["care_moved"] = schedule.coordinate(w, blocks, children if growth else None)
        if sum(p["care"] for p in adults) != sum(h for _, _, h in blocks):
            raise ValueError("照护协调改变了已分配的照护总量")
    return adults


def self_employed_hours(cfg, p, hours):
    if cfg.get("balance42"):
        if p.get("careShift42"):
            hours = min(4, hours)
        if p["energy"] < 35 or p.get("debt", 0) >= 600 or p.get("hours42") == "缩短2小时":
            return max(1, hours - 2)
        if not p.get("careShift42") and p.get("hours42") == "延长2小时" and p["energy"] > 45:
            return min(cfg["work_limit"], hours + 2, 10 - p["care"])
        return hours
    if p["cash"] < 55 and p["energy"] > 45:
        return min(cfg["work_limit"], hours + 2, 10 - p["care"])
    if p["energy"] < 35 or p.get("debt", 0) >= 600:
        return max(1, hours - 2)
    return hours


def employment(w, adults, r, study=None, decisions=None):
    cfg = w["cfg"]
    available = [p for p in adults if not p.get("late_shift")]
    if not cfg.get("social30"):
        inst.business(w, available, transfer, note)
    present = {p["id"] for p in adults}
    if study:
        study.ready = present
    reserved = {}
    for absent in w["people"]:
        deal = absent["contract"]
        if (
            absent["alive"]
            and (absent.get("sick") or absent.get("excused") == w["day"])
            and deal
            and deal[1] >= w["day"]
        ):
            reserved[deal[0]] = reserved.get(deal[0], 0) + 1
    openings = []
    applicants = []
    # Outstanding obligations have priority over new investments and recruitment.
    workers = [p for p in adults if p["contract"] and p["contract"][1] >= w["day"]]
    r.shuffle(workers)
    for p in workers:
        firm, _, pay = p["contract"]
        boss = w["people"][firm]
        reason = None
        if not cfg["hiring"] or not boss["alive"] or not boss["tool"]:
            reason = "closed"
        elif firm not in present:
            reason = "employer_absent"
        elif len(boss["staff"]) + reserved.get(firm, 0) >= inst.capacity(boss):
            reason = "capacity"
        elif boss["cash"] < pay:
            reason = "cash"
        elif boss["care"] >= 6 or (p["care"] >= 4 and not p.get("late_shift")):
            reason = "care"
        if reason:
            if study:
                study.breaks[p["id"]] = reason
                if (
                    study.leave
                    and reason in ("employer_absent", "care")
                    and not inst.interrupted(boss)
                    and branches.preserve(w, p)
                ):
                    reserved[firm] = reserved.get(firm, 0) + 1
                    p["job"] = "临时缺勤"
                    continue
            if w["cfg"].get("civic") and reason in ("cash", "closed"):
                from .society import remember_trade

                remember_trade(
                    w, p, boss, "岗位中断" if reason == "closed" else "雇方资金不足"
                )
            p["contract"] = None
            note(w, p, "岗位停业、照护或政策变化，合同提前结束", "就业", boss)
            continue
        transfer(w, boss, p, pay, "劳动工资")
        p.update(worker=firm, job=JOBS[boss["work"]], paid=pay)
        boss["staff"].append(p["id"])
        event(w, p, boss, "work")
        event(w, boss, p, "work")
    if cfg.get("social30") and decisions:
        from . import firm35

        firm35.offer(w, available, reserved)
    plans = decisions.work(w, available, reserved) if decisions else {}
    if cfg.get("social30"):
        for p in available:
            if p.pop("buyHouse", None) == "购房":
                inst.purchase_home(w, p, transfer, note)
        inst.business(w, available, transfer, note)
    for p in adults:
        if p.get("late_shift"):
            if p["staff"]:
                p["job"] = JOBS[p["work"]]
            elif p["worker"] is None:
                p["job"] = "家庭照护"
            continue
        if p.get("excused") == w["day"]:
            continue
        if p["care"] >= 6:
            p["job"] = "家庭照护"
            continue
        if cfg["compute"] == "universal":
            p["compute"] = 1
        elif cfg["compute"] == "paid" and p["cash"] > 35 and r.random() < 0.45:
            transfer(w, p, None, 2, "算力")
            p["compute"] = 1
        if p["worker"] is not None:
            continue
        permission = plans.get(p["id"])
        if permission == "pass":
            p["job"] = "本次休息"
            continue
        if permission and permission.startswith("job"):
            p["work"] = int(permission[3:])
        if permission in (None, "crew"):
            inst.investment(w, p, r, transfer, note)
        if (
            permission is None
            and active(w, "boom")
            and not p["staff"]
            and not p.get("greenAssigned")
            and w.get("newSlots", 0)
            and (p["work"] is None or p["work"] // 3 != inst.GREEN)
        ):
            p["work"] = r.randrange(36, 39)
            w["newSlots"] -= 1
            p["greenAssigned"] = True
            note(w, p, "承接新能源项目，进入新行业", "产业")
        if (
            p["work"] is None
            or p["work"] // 3 in w.get("retired", [])
            or (
                permission is None
                and not p["staff"]
                and r.random() < 0.045 * (p["traits"][0] / 50)
            )
        ):
            p["work"] = r.choice(structure.occupations(w, JOBS))
        p["job"] = JOBS[p["work"]]
        normal = HOURS[p["work"] // 3]
        p["outside"] = economy.outside_option(w, p, normal)
        # A machine need not be used. Bid for work when not committed to a crew.
        seek = not p["tool"] or (
            not p["staff"]
            and not reserved.get(p["id"])
            and p["outside"] < w.get("last_wage", 0) - 0.4 * normal
        )
        if permission is not None:
            seek = permission == "seek"
            if permission not in ("seek", "crew"):
                p["unfilled"] = 0
                continue
        if cfg["hiring"] and p["care"] < 4 and seek:
            applicants.append(p)
            p["unfilled"] = 0
            continue
        if p["tool"] and cfg["hiring"] and p["stock"] < 4:
            offer = economy.quote(w, p, normal)
            if not offer:
                p["unfilled"] = 0
                continue
            p["last_quote"] = offer
            limit = (
                inst.capacity(p)
                - int(p.get("upgraded", False))
                - int(w.get("rationed", False))
            )
            reserve = max(16, w["price"] + 10) if cfg.get("balance43") else 16
            positions = max(
                0,
                min(
                    limit - len(p["staff"]) - reserved.get(p["id"], 0),
                    (p["cash"] - reserve) // offer,
                ),
            )
            p["posted"] = positions
            openings.extend([(p, offer)] * positions)
        p["unfilled"] = 0
    if study:
        study.applicants = {p["id"] for p in applicants}
    # Renewal requires an affordable posted slot. A worker can refuse or leave.
    r.shuffle(openings)
    r.shuffle(applicants)
    for p in applicants.copy():
        deal = p["contract"]
        p["contract"] = None
        if not deal:
            continue
        firm, until, pay = deal
        if cfg.get("living27") and w["day"] > until:
            history = p.get("outputRecord", [])
            if len(history) >= 3 and all(row == [firm, 0] for row in history[-3:]):
                note(w, p, "连续三班无交付，原岗位不自动续约，仍可求职", "就业")
                continue
        pos = next((k for k, (b, _) in enumerate(openings) if b["id"] == firm), None)
        if pos is None:
            continue
        if study:
            study.offers.add(p["id"])
        if w["day"] > until:
            new_boss, new_pay = openings[pos]
            shift = min(cfg["work_limit"], HOURS[new_boss["work"] // 3])
            if cfg["term"] == 1 or new_pay - 0.4 * shift < p["outside"]:
                continue
            until = w["day"] + cfg["term"] - 1
            pay = openings[pos][1]
        boss, _ = openings.pop(pos)
        p["contract"] = [firm, until, pay]
        transfer(w, boss, p, pay, "劳动工资")
        p.update(worker=firm, job=JOBS[boss["work"]], paid=pay)
        boss["staff"].append(p["id"])
        p["renewed"] = True
        applicants.remove(p)
        event(w, p, boss, "work")
        event(w, boss, p, "work")
        note(w, p, "与" + boss["name"] + "续约", "就业", boss)
    for p in adults:
        if p["worker"] is None and p.get("excused") != w["day"]:
            p["contract"] = None
    r.shuffle(applicants)
    for p in applicants:
        if not openings:
            break
        sampled = r.sample(
            range(len(openings)), min(len(openings), 2 + p["compute"] * 3)
        )

        def expected(k, referral=p["ref"]):
            boss, wage = openings[k]
            return (
                wage
                - 0.4 * min(cfg["work_limit"], HOURS[boss["work"] // 3])
                + 2 * (referral == boss["id"] or boss["id"] in p.get("leads43", ()))
            )

        pick = max(sampled, key=expected)
        boss, wage = openings[pick]
        reserve = p["outside"]
        if p.get("debt", 0) > 300 and r.random() < 0.15:
            reserve += r.choice([-2, 2])
        p["compared"] = True
        p["reasoning"].append(
            f"比较 {len(sampled)} 个空缺，最佳日薪 {wage}，岗位评分 {expected(pick):.1f}，自营替代值 {reserve:.1f}"
        )
        if expected(pick) < reserve:
            p["declined"] = True
            continue
        openings.pop(pick)
        transfer(w, boss, p, wage, "劳动工资")
        p["contract"] = [boss["id"], w["day"] + cfg["term"] - 1, wage]
        p.update(worker=boss["id"], job=JOBS[boss["work"]], paid=wage)
        boss["staff"].append(p["id"])
        event(w, p, boss, "work")
        event(w, boss, p, "work")
        note(w, p, f"接受{boss['name']}的工作，日薪 {wage}", "就业", boss)
    if sum(p.get("posted", 0) for p in adults) != (
        len(openings)
        + sum(
            p.get("renewed", False)
            or (p.get("compared", False) and not p.get("declined", False))
            for p in adults
        )
    ):
        raise ValueError("新发岗位与录用、续约、未招满数量不符")
    w["vacancies"] = len(openings)
    for boss, _ in openings:
        boss["unfilled"] += 1
    wages = [p["paid"] for p in adults if p["worker"] is not None]
    w["last_wage"] = mean(wages) if wages else 0
    for p in adults:
        if p["job"] == "本次休息" or (p.get("late_shift") and p["job"] == "家庭照护"):
            p["ref"] = None
            continue
        if p["staff"]:
            p["reasoning"].append(f"已签 {len(p['staff'])} 份用工合同，先付工资再销售")
        elif p["worker"] is not None:
            p["reasoning"].append(
                f"在 {w['people'][p['worker']]['name']} 处工作，合同计划至第 {p['contract'][1]} 天"
            )
        elif p["care"] < 6:
            p["reasoning"].append(
                "本日自行生产，独自承担滞销风险"
                if p["coop"] is None
                else "参与合作生产"
            )
        p["ref"] = None
        if p["job"] in ("家庭照护", "临时缺勤"):
            continue
        owner = w["people"][p["worker"]] if p["worker"] is not None else p
        family = owner["work"] // 3
        hours = min(cfg["work_limit"], HOURS[family], 10 - p["care"])
        if not p["staff"] and p["worker"] is None:
            if p["cash"] < economy.UNIT_COST or (
                not (cfg.get("social30") and plans.get(p["id"], "").startswith("job"))
                and economy.expected_margin(w, p, family, hours, HOURS[family]) <= 0
            ):
                p["job"] = "暂缓生产"
                p["reasoning"].append("投入不足或预计回报不足，保留现金")
                continue
            hours = self_employed_hours(cfg, p, hours)
        p.update(site=WORKSITE[family], hours=hours, practiced=family)
    # Self-employed residents may pool output before the market.
    willing = [
        p
        for p in adults
        if (not decisions or p.get("pool") == "合作")
        and p["hours"]
        and not p["tool"]
        and p["worker"] is None
        and (p.get("pool") == "合作" or r.random() < 0.12)
    ]
    r.shuffle(willing)
    if w["cfg"].get("civic"):
        # Co-op members consenting to pool output have a shared matching venue.
        willing.sort(
            key=lambda p: (
                p.get("club", "")
                if w.get("clubs", {}).get(p.get("club"), {}).get("name") == "合作社"
                else ""
            )
        )
    for a, b in zip(willing[::2], willing[1::2]):
        a["coop"], b["coop"] = b["id"], a["id"]
        event(w, a, b, "work")
        event(w, b, a, "work")


def market(w, people, adults, r, study=None, decisions=None):
    opening_stock = {p["id"]: p["stock"] for p in adults}
    if w["cfg"].get("civic"):
        from . import industry

        industry.supply(w)
    else:
        inst.purchase(w, adults, transfer)
    sellers = [p for p in adults if p["stock"]]
    price = min(
        18, w["price"] + 2 * int(any(p.get("dominant") and p["tool"] for p in sellers))
    )
    supply = sum(p["stock"] for p in sellers)
    if w["cfg"].get("balance42"):
        from . import markets42

        markets42.reserve_food_grants(w, people, price)
    if study:
        study.before_market(people, price)
    instructions = decisions.orders(w, people, price) if decisions else {}
    orders = []
    own_use = 0
    for p in people:
        if p.get("away"):
            continue
        if not p.get("ordering", False):
            continue
        target = (
            1
            if p["age"] < 18
            else (
                1
                + int(p["cash"] > 45 and r.random() < 0.68 + effect(w, "demand"))
                + int(p["cash"] > 130 and r.random() < 0.38 + effect(w, "demand"))
            )
        )
        if p["id"] in instructions:
            demand = instructions[p["id"]]
        else:
            demand = economy.restock(p.get("pantry", p["saved_food"]), target)
        if w["cfg"].get("civic"):
            p["foodRequest"] = [demand, p["cash"], price]
        if not demand:
            continue
        if p["cash"] < price and p["stock"]:
            # The owner's own stock can feed the household without a cash sale.
            p["stock"] -= 1
            p["food"] += 1
            own_use += 1
        else:
            available_cash = p["cash"] + p.get("foodCredit42", 0)
            orders.extend([p] * min(demand, available_cash // price))
    if w["cfg"].get("civic"):
        # Every solvent customer gets a chance at one pack before second orders.
        rounds = [[], [], []]
        counters = {}
        for buyer in orders:
            n = counters.get(buyer["id"], 0)
            rounds[n].append(buyer)
            counters[buyer["id"]] = n + 1
        for group in rounds:
            r.shuffle(group)
        if w["cfg"].get("balance42") and w.get("rationed"):
            # The queue pops from the end. Preserve the lottery within each tier.
            rounds[0].sort(
                key=lambda p: (not p.get("pantry"), not p.get("pantry") and not p["meals"])
            )
        orders = [p for group in reversed(rounds) for p in group]
    else:
        r.shuffle(orders)
    r.shuffle(sellers)
    demand = len(orders) + own_use
    # Buyers can return to one actual recent supplier. Open offers rotate fairly.
    traded = repeat = 0
    cash_sales = {}
    available = {p["id"]: p for p in sellers if p["stock"]}
    queue = list(available)
    while orders and available:
        buyer = orders.pop()
        known = buyer.get("last_shop")
        returning = (
            known in available
            and w["day"] > buyer.get("last_shop_day", 0)
            and w["day"] - buyer.get("last_shop_day", 0) <= 28
            and r.random() < 0.25
        )
        if returning:
            seller = available[known]
            repeat += 1
        else:
            while queue and queue[-1] not in available:
                queue.pop()
            if not queue:
                queue = list(available)
                r.shuffle(queue)
            seller = available[queue.pop()]
            if seller is buyer and len(available) > 1:
                seller = next(
                    other for other in available.values() if other is not buyer
                )
        if seller is buyer:
            own_use += 1
        else:
            if buyer.get("foodCredit42"):
                transfer(w, None, buyer, buyer["foodCredit42"], "晚市首份补差")
            transfer(w, buyer, seller, price, "商品交易")
            seller["sales"] += price
            cash_sales[seller["id"]] = cash_sales.get(seller["id"], 0) + 1
            if w["cfg"].get("civic"):
                from .society import remember_trade

                remember_trade(w, buyer, seller, "买到食材")
            buyer.update(last_shop=seller["id"], last_shop_day=w["day"])
            traded += 1
        buyer["food"] += 1
        seller["stock"] -= 1
        if not seller["stock"]:
            del available[seller["id"]]
    if supply:
        sales = traded if w["cfg"].get("balance42") else traded + own_use
        w["sell_rate"] = 0.8 * w.get("sell_rate", 1) + 0.2 * sales / supply
    w["price"] = clip(w["price"] + (demand > supply) - (supply > demand * 1.15), 6, 15)
    waste = 0
    discarded = []
    bank = w["cfg"].get("reserve_food", False)
    if not (bank and w["cfg"].get("adaptive_reserve")):
        w.pop("food_shortfalls", None)
    for p in adults:
        initial = opening_stock[p["id"]]
        if initial:
            sold = initial - p["stock"]
            if w["cfg"].get("balance42"):
                sold = cash_sales.get(p["id"], 0)
            p["sell_rate"] = 0.8 * p.get("sell_rate", 1) + 0.2 * sold / initial
        saved = min(4, p["stock"] // 2)
        if bank or w["cfg"].get("recover_food"):
            discarded.extend([p] * (p["stock"] - saved))
        waste += p["stock"] - saved
        p["stock"] = saved
    recovered = 0
    store = {}
    if bank:
        lottery = random.Random(f"{w['seed']}/recovery/{w['day']}")
        store = resilience.distribute(w, people, discarded, lottery, transfer)
        # Only today's packs can be subtracted from today's potential waste.
        recovered = store["freshPacks"] + store["reserveStored"]
        waste -= recovered
    elif w["cfg"].get("recover_food"):
        lottery = random.Random(f"{w['seed']}/recovery/{w['day']}")
        recovered = household.recover(w, people, discarded, lottery, transfer)
        waste -= recovered
    if (
        waste < 0
        or supply
        != traded + own_use + sum(p["stock"] for p in adults) + waste + recovered
    ):
        raise ValueError("晚市库存不守恒")
    w["market"] = dict(
        price=price,
        supply=supply,
        demand=demand,
        sold=traded,
        ownUse=own_use,
        repeat=repeat,
        waste=waste,
    )
    if w["cfg"].get("civic") and not bank:
        # Count before supper. A paid order, an empty pantry and a missed meal are distinct.
        waiting = sum(
            1
            for p in people
            if p.get("ordering")
            and not p.get("away")
            and not p.get("pantry", 0)
            and not p["food"]
        )
        w["market"].update(eligible=waiting + recovered, unserved=waiting)
    if bank:
        w["market"].update(store)
    else:
        if w["cfg"].get("recover_food"):
            w["market"].update(recovered=recovered, recoveryCost=recovered)
        if w.get("reserve_lots"):
            opening, expired = resilience.expire(w)
            w["market"].update(
                reserveOpen=opening,
                reserveExpired=expired,
                reserveClose=opening - expired,
            )


def close_books(w, adults):
    """Charge late production and share net proceeds before settling taxes."""
    # Settle both sides of cooperation before computing either partner's taxes.
    for p in adults:
        p["co_net"] = 0
    for p in adults:
        if p["coop"] is None:
            continue
        partner = w["people"][p["coop"]]
        difference = (p["sales"] - p["input_cost"]) - (
            partner["sales"] - partner["input_cost"]
        )
        if difference > 0:
            amount = min(p["cash"], difference // 2)
            transfer(w, p, partner, amount, "合作分红")
            p["co_net"] -= amount
            partner["co_net"] += amount
    for p in adults:
        if w["cfg"].get("living27") and p["worker"] is not None:
            row = [p["worker"], p.get("beforeInputs", 0)]
            p["outputRecord"] = (p.get("outputRecord", []) + [row])[-3:]
        costs = sum(-v for desc, v in p["balance"] if desc == "劳动工资" and v < 0)
        p["profit"] = p["sales"] + p["co_net"] - costs - p["input_cost"]
        if p.get("hours") and p["worker"] is None and not p["staff"]:
            previous = p.get("solo_net")
            p["solo_net"] = (
                p["profit"] if previous is None else 0.8 * previous + 0.2 * p["profit"]
            )
        p["loss"] = p["loss"] + 1 if p["profit"] < 0 else 0
        if w["cfg"].get("balance43"):
            from . import policy43

            tax = policy43.income_tax(p["profit"] + p["paid"])
        else:
            tax = round(max(0, p["profit"] + p["paid"]) * w["cfg"]["tax"] / 100)
        transfer(w, p, None, min(p["cash"], tax), "税费")
        inst.settle(w, p, transfer)
        if p["missed_meals"] and p["cash"] < w["market"]["price"]:
            p["impulse"] -= 10
        p["reasoning"].append(
            f"产出 {p['units']} 件，个人售货 {p['sales']} 币，工资收入 {p['paid']} 币"
        )


def consume(w, people, r):
    if w["cfg"].get("civic"):
        from .industry import shop

        if "industry" not in w or not w.get("market"):
            return
        shop(w, people)
        return
    # Optional purchases compete with investment. Prices are in town coins.
    for p in people:
        if (
            active(w, "reform")
            and p["age"] >= 18
            and p["food"] > 0
            and r.random() < 0.25
        ):
            p["study"] = 1
            p["newCourse"] = True
            w["schoolPlaces"] += 1
            p["reasoning"].append("报名免费夜校，完成后获得技能")
            continue
        if p["age"] < 18 or p["cash"] < 28:
            continue
        options = [("食材", 5, 5), ("外卖", 11, 12), ("技能课", 14, 4), ("休息", 0, 0)]
        if p["cash"] > 120 and not p.get("bed", 0):
            options.append(("床垫", 65, 10))
        portions = (
            p.get("pantry", p["saved_food"]) + p["food"] * economy.SERVINGS_PER_UNIT
        )
        if not economy.restock(portions, 3):
            options = [
                action for action in options if action[0] not in ("食材", "外卖")
            ]
        if portions == 0:
            item, cost, benefit = options[0]
        elif r.random() < 0.24:
            item, cost, benefit = r.choice(options)
        else:
            continue
        if not cost:
            continue
        transfer(w, p, None, cost, item)
        p["impulse"] += benefit
        p["purchases"] = (p["purchases"] + [[w["day"], item, cost]])[-6:]
        if item == "床垫":
            p["bed"] = 90
        elif item == "技能课":
            p["study"] = 1
        else:
            p["food"] += 1


def social(w, people, r):
    cfg = w["cfg"]
    day = w["day"]
    available = {p["id"]: p for p in people}
    groups = {}
    for p in people:
        group = "all" if cfg["open_clubs"] else p["site"]
        groups.setdefault((group, p["age"] >= 18), []).append(p)
    for p in people:
        if p["id"] not in available:
            continue
        del available[p["id"]]
        if p["care"] >= 5 or p["age"] < 6 or p["energy"] < 18:
            continue
        if r.random() > 0.48 + p["traits"][2] / 200 + p[
            "social_need"
        ] / 500 + 0.2 * effect(w, "culture"):
            continue
        known = [i for i in friends(w, p) if i in available]
        key = ("all" if cfg["open_clubs"] else p["site"], p["age"] >= 18)
        candidates = [
            q
            for q in groups[key]
            if q["id"] in available and q["care"] < 5 and q["age"] >= 6
        ]
        if known and r.random() < 0.6:
            candidates = [available[i] for i in known if available[i]["care"] < 5]
        if not candidates:
            continue
        q = r.choice(candidates)
        p["reasoning"].append(f"有 {len(candidates)} 位可邀对象，尝试邀请{q['name']}")
        # Group beliefs affect willingness only through learned, local experience.
        bias = p["group"].get(q["role"], 0) if cfg["learning"] else 0
        if (
            r.random() > 0.82 + bias * 0.15
            or r.random() > 0.82 + q["group"].get(p["role"], 0) * 0.15 * cfg["learning"]
        ):
            continue
        del available[q["id"]]
        act = r.randrange(len(ACTS))
        cost = [0, 0, 2, 1, 5, 4, 1, 5, 1, 0][act // 3]
        if effect(w, "culture"):
            cost = 0
        if min(p["cash"], q["cash"]) < cost:
            act, cost = 0, 0
        was = q["id"] in friends(w, p)
        for a, b in [(p, q), (q, p)]:
            positive = r.random() < 0.84
            event(w, a, b, "social", positive)
            a.update(
                meet=b["id"], activity=ACTS[act], place=LEISURE[act // 3], fee=cost
            )
            transfer(w, a, None, cost, "娱乐消费")
            a["impulse"] += 12 if positive else -8
            if (
                was
                and a["cash"] < 15
                and b["cash"] > 80
                and r.random() < b["traits"][3] / 100
            ):
                transfer(w, b, a, 5, "朋友互助")
                link(a, b)["t"] = clip(link(a, b)["t"] + 8)
                note(w, a, "收到" + b["name"] + "的帮助", "互助", b)
            a["signals"] = (
                a["signals"]
                + [[day, b["id"], b["role"], int(positive), bool(b["tool"])]]
            )[-90:]
            if cfg["referral"] and was and b["staff"]:
                a["ref"] = b["id"]
                note(w, a, b["name"] + "分享了用工消息", "引荐", b)
            text = (
                r.choice(["下次还一起吗？", "最近忙吗？", "这里挺适合聊天的。"])
                if positive
                else "我想先回去休息。"
            )
            a["chat"] = (a["chat"] + [[day, b["id"], f"{b['name']}：{text}"]])[-5:]
            note(w, a, f"与{b['name']}一起{ACTS[act]}", "社交", b, False)
        if q["id"] not in friends(w, p):
            continue
        if not was:
            note(w, p, f"与{q['name']}成为朋友", "友谊", q)
        if not cfg["family"] or min(p["age"], q["age"]) < 18:
            continue
        if p["partner"] is not None or q["partner"] is not None:
            continue
        if (
            p["id"] in q["parents"]
            or q["id"] in p["parents"]
            or set(p["parents"]) & set(q["parents"])
        ):
            continue
        if r.random() < 0.42 and r.random() < 0.42:
            note(w, p, "与" + q["name"] + "约会", "约会", q)
            for a, b in [(p, q), (q, p)]:
                k = str(b["id"])
                a["dates"][k] = a["dates"].get(k, 0) + 1
            if p["dates"][str(q["id"])] >= 2:
                p["partner"], q["partner"] = q["id"], p["id"]
                p["since"] = q["since"] = day
                note(w, p, f"与{q['name']}确认伴侣关系", "家庭", q)
                note(w, q, f"与{p['name']}确认伴侣关系", "家庭", p, False)


def fade(people, day, w=None):
    balanced43 = bool(w and w["cfg"].get("balance43"))
    limit = 90 if balanced43 else 56
    for p in people:
        partner = p.get("partner")
        for peer_id, rel in p["links"].items():
            if balanced43 and partner is not None and str(partner) == peer_id:
                continue
            gap = day - rel["last"]
            if gap >= limit:
                was_friend = rel.get("friend")
                rel["friend"] = False
                if balanced43 and was_friend:
                    other = w["people"][int(peer_id)]
                    if other["alive"]:
                        entry = [
                            day,
                            f"{other['name']}#{other['id']}",
                            "友谊",
                            "久未联系已淡出",
                        ]
                        p["notices39"] = (p.get("notices39", []) + [entry])[-8:]
            if gap and not gap % 28:
                rel["l"] = round(50 + (rel["l"] - 50) * 0.95, 2)
                rel["f"] *= 0.9


def organize(w, adults, r):
    # A resident can propose a real event; only uncommitted guests can accept.
    free = [p for p in adults if p["meet"] is None and p["care"] < 4]
    hosts = [p for p in free if p["cash"] >= 22 and len(friends(w, p)) >= 2]
    if not hosts or r.random() > 0.45:
        return
    host = r.choice(hosts)
    activity = r.choice(["露天电影", "周末乐队", "邻里集市", "社区工坊"])
    guests = [
        p
        for p in free
        if p != host
        and p["cash"] >= 5
        and r.random() < (0.66 if p["id"] in friends(w, host) else 0.16)
    ][:9]
    if len(guests) < 3 or r.random() < 0.12:
        note(w, host, activity + "因人数或天气取消，未扣款", "活动")
        return
    transfer(w, host, None, 20, "活动场租")
    host.update(activity=activity, place=2)
    for p in guests:
        transfer(w, p, host, 5, "门票")
        p.update(activity=activity, place=2)
        event(w, p, host, "social")
        event(w, host, p, "social")
        note(w, p, "参加" + host["name"] + "组织的" + activity, "活动", host, False)
    note(
        w,
        host,
        f"举办{activity}，到场 {len(guests)} 人，结余 {5 * len(guests) - 20}",
        "活动",
    )


def families(w, people, r):
    day = w["day"]
    year = w["cfg"]["year"]
    present = {p["id"] for p in people}
    for p in people:
        if p["partner"] not in present or p["id"] > p["partner"]:
            continue
        q = w["people"][p["partner"]]
        if p["expect"] and day >= p["expect"]:
            kid = resident(len(w["people"]), day, [p["id"], q["id"]])
            w["people"].append(kid)
            for a in [p, q]:
                a["kids"].append(kid["id"])
                a["expect"] = None
                note(w, a, "迎来孩子 " + kid["name"], "出生", kid, a is p)
            continue
        if p["expect"]:
            continue
        if w["cfg"].get("civic"):
            continue
        if r.random() < 0.001:
            p["partner"] = q["partner"] = None
            note(w, p, "与" + q["name"] + "分开，保留监护义务", "家庭", q)
            continue
        if (
            day - p["since"] > year // 8
            and max(p["age"], q["age"]) < 48
            and max(len(p["kids"]), len(q["kids"])) < 2
            and p["cash"] + q["cash"] >= 100
            and r.random() < 0.1
            and r.random() < 0.1
        ):
            p["expect"] = q["expect"] = day + max(7, round(year * 0.75))
            note(
                w,
                p,
                f"与{q['name']}共同决定育儿，预计第 {p['expect']} 天迎接孩子",
                "家庭",
                q,
            )


def update_identity(w, p):
    evidence = [s for s in p["signals"] if w["day"] - s[0] <= 90]
    groups = {}
    for day, i, role, positive, owns in evidence:
        groups.setdefault(role, {})[i] = (positive, owns)
    p["group"] = {
        k: round(sum(x[0] - 0.84 for x in v.values()) / (len(v) + 6), 3)
        for k, v in groups.items()
        if len(v) >= 4 and k in ("雇主", "受雇", "自营")
    }
    if min(len(groups.get(k, {})) for k in ("雇主", "受雇")) >= 3:
        p["belief"] = round(
            100
            * (
                mean(v[1] for v in groups["雇主"].values())
                - mean(v[1] for v in groups["受雇"].values())
            )
        )
    else:
        p["belief"] = None
    peers = groups.get(p["role"], {})
    if len(peers) >= 3 and p["role"] in ("雇主", "受雇", "自营"):
        support = mean(v[0] for v in peers.values())
        p["identity"] = round(
            0.75 * p["identity"]
            + 25 * (0.4 * len(peers) / len(evidence) + 0.6 * support),
            2,
        )
    else:
        p["identity"] *= 0.95
    p["circles"] = {k: len(v) for k, v in groups.items()}
    if (
        w["cfg"]["learning"]
        and p["role"] in ("雇主", "受雇", "自营")
        and p["identity"] > 25
    ):
        text = {
            "雇主": "订单波动时，怎样保证下周还能发工资？",
            "受雇": "我们能不能把下周排班提前公布？",
            "自营": "我们一起采购，能不能减少损耗？",
        }[p["role"]]
        p["debate"] = (p["debate"] + [[w["day"], text]])[-3:]
        note(w, p, "关注议题：" + text, "议事", public=False)


def update_person(w, p, r):
    # The rolling label is descriptive. No contract grants a permanent identity.
    action = (
        "学习"
        if p["age"] < 18
        else "雇主"
        if p["staff"]
        else "受雇"
        if p["worker"] is not None
        else "自营"
        if p["minutes"].get("工作")
        else "病休"
        if p.get("sick")
        else "外出务工"
        if p.get("away")
        else "退休"
        if p.get("pensioner")
        else "转岗待业"
        if p.get("displaced") and not p.get("returned")
        else "未就业"
    )
    if p["age"] >= 18:
        p["labor_days"] = (p["labor_days"] + [action])[-180:]
    p["history"] = (p["history"] + [action])[-28:]
    prev = p["role"]
    if action == "学习":
        p["role"] = "成长中"
    elif len(p["history"]) >= 7:
        counts = {
            s: p["history"].count(s)
            for s in (
                "雇主",
                "受雇",
                "自营",
                "转岗待业",
                "病休",
                "外出务工",
                "退休",
                "未就业",
            )
        }
        winner = max(counts, key=counts.get)
        p["role"] = winner if counts[winner] > len(p["history"]) * 0.5 else "混合"
    if prev != p["role"]:
        note(w, p, f"近期劳动位置从{prev}转为{p['role']}", "流动")
    if w["day"] % 28 == 0:
        p["career"] = (p["career"] + [p["role"]])[-13:]
        if not w["cfg"].get("civic"):
            update_identity(w, p)
    spent = p["minutes"]
    sleep = spent.get("睡眠", 0) / 60
    tired = sum(spent.get(k, 0) for k in ("学习", "工作", "通勤", "照护")) / 60
    p["impulse"] -= min(12, p["debt"] // 120)
    p["mood"] = round(
        clip(0.65 * p["mood"] + p["impulse"] + min(2, p["meals"]) * 5 - 7, -100, 100), 1
    )
    p["drive"] = round(clip(0.5 * p["drive"] + 2 * tired - 12, -100, 100), 1)
    if w["day"] % 7 == 0:
        traits = p["traits"]
        for i, stimulus in enumerate(
            [
                p["fee"] > 0,
                p["units"] > 1,
                p["meet"] is not None,
                p["coop"] is not None,
                p["mood"] < 0,
            ]
        ):
            traits[i] = round(clip(0.96 * traits[i] + 2 + (1 if stimulus else -0.6)), 1)
    p["parts"] = [
        min(100, sleep * 12.5),
        min(100, p["meals"] * 100 / 3),
        min(100, p["cash"] * 100 // 91),
        clip(50 + p["impulse"] * 3 + len(friends(w, p)) * 3),
        clip(p["free"] * 100 / max(1, 1440 - sleep * 60)),
        min(100, 50 + p["skill"] * 2),
    ]
    p["welfare"] = round(mean(p["parts"]), 1)
    p["period"] = (p["period"] + [p["welfare"]])[-28:]
    p["balance_day"] = p["cash"] - p["start"]


def gini(values):
    ordered = sorted(values)
    n = len(ordered)
    if not sum(ordered):
        return 0
    return round(
        sum((2 * i - n - 1) * v for i, v in enumerate(ordered, 1)) / (n * sum(ordered)),
        4,
    )


def net_worth(w, p):
    return (
        p["cash"]
        + p["tool"] * p.get("basis", w["cfg"]["capital"]) / TOOL_LIFE
        + w.get("house_price", 145) * int(p.get("home", False))
        - p.get("loan", 0)
        - p.get("rentDebt", 0)
    )


def stats(w):
    people = [p for p in w["people"] if p["alive"]]
    adults = [p for p in people if p["age"] >= 18]
    founders = [p for p in people if p["id"] < w["initial"]]
    raw = [net_worth(w, p) for p in adults]
    wealth = [max(0, value) for value in raw]
    k = max(1, math.ceil(len(adults) / 10))
    steady = [
        p
        for p in adults
        if len(p["career"]) >= 3
        and len(set(p["career"][-3:])) == 1
        and p["career"][-1] == p["role"]
    ]
    return dict(
        day=w["day"],
        population=len(people),
        founders=len(founders),
        founderHappy=round(mean([p["welfare"] for p in founders] or [0]), 2),
        netMedian=round(median(raw or [0]), 2),
        negativeNet=sum(value < 0 for value in raw),
        childCash=sum(p["cash"] for p in people if p["age"] < 18),
        adultCash=sum(p["cash"] for p in adults),
        publicCash=w["fund"],
        activeBoss=sum(bool(p.get("staff")) for p in adults),
        ownUse=w.get("market", {}).get("ownUse", 0),
        missedMeals=sum(p.get("missed_meals", 0) for p in adults),
        gini=gini(wealth),
        top=round(100 * sum(sorted(wealth)[-k:]) / max(1, sum(wealth)), 1),
        happy=round(mean([p["welfare"] for p in people] or [0]), 1),
        owners=sum(p["role"] == "雇主" for p in adults),
        workers=sum(p["role"] == "受雇" for p in adults),
        assets=sum(p["tool"] > 0 for p in adults),
        couples=sum(p["partner"] is not None for p in adults) // 2,
        ties=sum(len(friends(w, p)) for p in people) // 2,
        contracts=sum(len(p.get("staff", [])) for p in adults),
        children=len(people) - len(adults),
        stableBoss=sum(p["role"] == "雇主" for p in steady),
        freeGini=gini([p.get("free", 0) for p in adults]),
        freeMinutes=round(mean([p.get("free", 0) for p in adults] or [0]), 1),
        autonomy=round(
            100
            * sum(p.get("free", 0) for p in adults)
            / max(
                1,
                sum(
                    sum(p["minutes"].values()) - p["minutes"].get("睡眠", 0)
                    for p in adults
                ),
            ),
            1,
        ),
        debtMinutes=round(mean([p["debt"] for p in adults] or [0]), 1),
        debtGini=gini([p["debt"] for p in adults]),
        studyMinutes=round(
            mean([p["minutes"].get("学习", 0) for p in adults] or [0]), 1
        ),
        socialMinutes=round(
            mean([p["minutes"].get("社交", 0) for p in adults] or [0]), 1
        ),
        missedRate=round(
            100
            * sum(len(p["missed"]) for p in adults)
            / max(1, sum(p.get("offers", 0) for p in adults)),
            1,
        ),
        windows=round(mean([p.get("windows", 0) for p in adults] or [0]), 1),
        choices=round(mean([len(p["decisions"]) for p in adults] or [0]), 1),
        shock=(w.get("shock") or {}).get("name", ""),
        shockStart=(w.get("shock") or {}).get("start", 0),
        shockEnd=(w.get("shock") or {}).get("end", 0),
        output=sum(p.get("units", 0) for p in adults),
        salesUnits=w.get("market", {}).get("sold", 0),
        price=w.get("market", {}).get("price", w["price"]),
        transit=round(mean([p["minutes"].get("通勤", 0) for p in adults] or [0]), 1),
        **economy.labor_metrics(adults),
        entrants=sum(p.get("compared", False) for p in adults),
        declines=sum(p.get("declined", False) for p in adults),
        renewals=sum(p.get("renewed", False) for p in adults),
        postings=sum(p.get("posted", 0) for p in adults),
        inputCosts=sum(p["input_cost"] for p in adults),
        repeatSales=w.get("market", {}).get("repeat", 0),
        skillMedian=round(median([p["skill"] for p in adults] or [0]), 3),
        skillCeiling=sum(p["skill"] >= 29.99 for p in adults),
        **structure.metrics(w, people, adults),
        **inst.metrics(w, adults),
        stableWorker=sum(p["role"] == "受雇" for p in steady),
    )


def advance(w, until=1440, *, study=None, decisions=None):
    from .clockwork import run

    modern = w["cfg"].get("civic", False)
    if modern and decisions and not hasattr(decisions, "ask"):
        raise ValueError("接口须提供有效的决策会话")
    if modern and w["cfg"]["learning"]:
        raise ValueError("新世界不允许角色反馈")
    if (
        decisions
        and not modern
        and any(
            w["cfg"].get(key)
            for key in ("joint_food", "family_supper", "recover_food", "reserve_food")
        )
    ):
        raise ValueError("家庭出资、分餐和余货回收仅用于规则实验")
    if decisions and (until != 1440 or study or w["cfg"]["learning"]):
        raise ValueError("接口试验只支持独立、完整日，关闭角色偏好")
    if w["cfg"].get("crisis29") and not w["cfg"].get("living27"):
        raise ValueError("0.29 需要生活与生存规则")
    if w["cfg"].get("living27") and not (modern and w["cfg"].get("survival26")):
        raise ValueError("0.27 需要生存规则和市民经济")
    if until not in range(0, 1441, 5) or w.get("minute", 1440) != 1440:
        raise ValueError("请从完整日快照开始，目标须为五分钟的倍数")
    if modern:
        from . import society

        controller = getattr(decisions, "controller", society.Controller)(decisions)
    w["day"] += 1
    day = w["day"]
    r = random.Random(f"{w['seed']}-{day}")
    if modern:
        society.begin(w, decisions is not None)
    dawn(w)
    w.pop("other_support", None)
    w.update(events=[], ledger=[], slots=w["cfg"]["care"])
    people = [p for p in w["people"] if p["alive"]]
    r.shuffle(people)
    for p in people:
        p.pop("recovered_pack", None)
        p.pop("meal_given", None)
        p.pop("meal_received", None)
        p.update(
            balance=[],
            start=p["cash"],
            coop=None,
            reasoning=[],
            input_cost=0,
            compared=False,
            declined=False,
            renewed=False,
            posted=0,
            practiced=None,
            late_shift=0,
            co_net=0,
            study=0,
            bed=max(0, p.get("bed", 0) - 1),
        )
        economy.retain_skills(p)
        age = (day - p["born"]) // w["cfg"]["year"]
        if age == 18 and p["age"] < 18:
            p.update(history=[], career=[], labor_days=[], role="待观察")
            note(w, p, "成年，独立进入劳动力市场", "家庭")
        p["age"] = age
        if w["cfg"].get("living27"):
            p.update(
                travelPass=False,
                beforeInputs=0,
                repairs=max(0, p.get("repairs", 0) - 1),
            )
        resilience.begin(w, p)
        cause = p.get("fatal26")
        if cause or (
            age >= 72
            and (
                age >= 95 or r.random() < (0.04 + (age - 72) * 0.009) / w["cfg"]["year"]
            )
        ):
            if cause:
                p.update(
                    deathCause=cause,
                    deathDay=day,
                    minutes={},
                    meals=0,
                    saved_food=0,
                    pantry=0,
                    job="已离世",
                    hours=0,
                    units=0,
                )
            if modern:
                w["foodAudit"]["retired"] += p["stock"]
                p["stock"] = 0
            p["alive"] = False
            p.update(role="已离世", staff=[], worker=None, plan=[], contract=None)
            w["deaths"] += 1
            due = p.get("loan", 0)
            if due:
                paid = min(p["cash"], due)
                transfer(w, p, None, paid, "遗产偿还设备款")
                w["badDebt"] = w.get("badDebt", 0) + due - paid
                p["loan"] = 0
            heirs = [w["people"][i] for i in p["kids"] if w["people"][i]["alive"]]
            if heirs and w["cfg"]["inherit"]:
                for k, h in enumerate(heirs):
                    transfer(w, p, h, p["cash"] // (len(heirs) - k), "遗产")
            transfer(w, p, None, p["cash"], "遗产归公")
            if p["partner"] is not None:
                w["people"][p["partner"]].update(partner=None, expect=None)
            note(w, p, (cause or "") + "离世，完成遗产结算", "家庭")
    people = [p for p in people if p["alive"]]
    # Departure, retirement and retraining can clear the booking before the
    # clock sees it. These residents waived their usual midnight sleep for it.
    booked_nights = (
        {p["id"] for p in people if p.get("tomorrow_night")}
        if w["cfg"].get("social30")
        else set()
    )
    inst.prepare(w, people, transfer, note)
    structure.before_accounts(w, people, JOBS, note)
    adults = money(w, people, r)
    structure.after_accounts(w, people)

    if study:
        study.begin(w, people)
    run(
        w,
        people,
        adults,
        until,
        study=study,
        decisions=controller if modern else decisions,
        booked_nights=booked_nights,
    )
    if until < 1440:
        return w
    close_books(w, adults)
    for p in adults:
        if modern or w["cfg"].get("coordinate_care") or w["cfg"].get("rotate_care"):
            p["care_week"] = (p.get("care_week", []) + [p["care"]])[-7:]
        if p["late_shift"] and p["hours"]:
            if (
                p["hours"] != p["late_shift"]
                or p["minutes"].get("工作", 0) != 60 * p["hours"]
            ):
                raise ValueError("错峰班次没有完成原定工时")
        p["balance_day"] = p["cash"] - p["start"]
    structure.contacts(w, people)
    fade(people, day, w)
    for p in people:
        if w["cfg"].get("nutrition_health"):
            resilience.settle_health(p)
        if w["cfg"].get("child_growth") and p["age"] < 18:
            resilience.settle_child(w, p)
        update_person(w, p, r)
        if w["cfg"].get("survival26"):
            from .survival26 import settle

            if w["cfg"].get("crisis29"):
                from .relief29 import settle_care

                settle_care(w, p)
            else:
                settle(p)
            if w["cfg"].get("living27"):
                from .living27 import health

                health(w, p)
    if w["fund"] < 0 or any(p["cash"] < 0 for p in w["people"]):
        raise ValueError("负账户")
    if sum(p["cash"] for p in w["people"]) + w["fund"] != w["total"]:
        raise ValueError("总资金不守恒")
    for p in people:
        if len(p["staff"]) > inst.capacity(p) or (
            p["staff"] and p["worker"] is not None
        ):
            raise ValueError("用工约束冲突")
        if p["worker"] is not None and p["id"] not in w["people"][p["worker"]]["staff"]:
            raise ValueError("合同记录不一致")
    if modern:
        society.end(w)
        if getattr(decisions, "assisted", False):
            decisions.close_day(w)
    elif decisions:
        decisions.remember(w)
    w["history"].append(stats(w))
    return w
