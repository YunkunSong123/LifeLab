"""Durable occupation closures and a stylized social contact shock."""

import random
from statistics import mean

from .institutions import interrupted
from .shocks import active, effect

# Families of occupations, never a resident list.
ROUTINE = (0, 2, 9)


def before_accounts(w, people, jobs, note):
    day = w["day"]
    opening = (w.get("shock") or {}).get("start") == day
    if (
        (opening and effect(w, "automation")) or day == w.get("diffusion_day")
    ) and not w.get("retired"):
        w["retired"] = list(ROUTINE)
        w["reform_day"] = day
        for p in people:
            if p["age"] < 18:
                continue
            employer = p.get("worker")
            owner = p if employer is None else w["people"][employer]
            work = owner["work"]
            if work is not None and work // 3 in ROUTINE:
                p.update(
                    displaced=day,
                    previous_job=jobs[work],
                    training=0,
                    returned=None,
                    contract=None,
                    tomorrow_night=False,
                )
                note(w, p, f"{jobs[work]}岗位退出，进入转岗队列", "转岗")
    # Work, household and leisure contacts are collected before daily fields reset.
    sick_count = 0
    new_cases = []
    for p in people:
        p["sick"] = max(p.get("sick_until", 0), p.get("restUntil", 0)) >= day
        p["incubating"] = False
        p["case_source"] = ""
        if p.get("sick_until", 0) >= day:
            sick_count += 1
        elif p.get("exposure"):
            new_cases.append((p, p["exposure"]))
        p["exposure"] = None
    if opening and effect(w, "wave"):
        pool = sorted(
            [p for p in people if not p["sick"] and p.get("immune_until", 0) < day],
            key=lambda p: p["id"],
        )
        rng = random.Random(f"{w['seed']}/arrivals/{day}")
        for p in rng.sample(pool, min(len(pool), max(1, len(people) // 20))):
            new_cases.append((p, "外部输入"))
    for p, source in new_cases:
        if p["incubating"]:
            continue
        p.update(
            incubating=True,
            case_source=source,
            sick_until=day + 3,
            immune_until=day + 30,
        )
        p["case_log"] = (p.get("case_log", []) + [[day, source]])[-6:]
    w["school_closed"] = sick_count >= max(1, len(people) * 0.10)
    w["new_cases"] = sum(p["incubating"] for p in people)


def after_accounts(w, people):
    for p in people:
        if p.get("displaced") and not p.get("returned"):
            p["job"] = "转岗待业"
        if interrupted(p):
            p["job"] = "外出务工" if p.get("away") else "退休"
        if p["sick"]:
            p["job"] = "病休"
            p["impulse"] -= 6
        if p["age"] < 18 and w["school_closed"] and not p["sick"]:
            p["job"] = "居家学习" if p["age"] >= 6 else "居家照护"


def contacts(w, people):
    # No same-day cascade. Only tomorrow's model can act on today's contacts.
    infectious = [
        p
        for p in people
        if p["incubating"]
        or (
            p["sick"]
            and (
                not w.get("cfg", {}).get("living27")
                or p.get("sick_until", 0) >= w["day"]
            )
        )
    ]
    if not infectious:
        return
    day = w["day"]
    rng = random.Random(f"{w['seed']}/contacts/{day}")

    def expose(i, source):
        if i is None:
            return
        other = w["people"][i]
        if (
            other["alive"]
            and other.get("immune_until", 0) < day
            and not other.get("exposure")
            and rng.random() < 0.38
        ):
            other["exposure"] = source

    for p in infectious:
        for i in [p["partner"], *p["parents"], *p["kids"]]:
            expose(i, "家庭")
        if p["sick"]:
            continue
        expose(p["meet"], "共同活动")
        if p["hours"]:
            peers = [
                q
                for q in people
                if q["hours"]
                and q["site"] == p["site"]
                and q is not p
                and any(
                    a < d and c < b
                    for a, b, _, _, k in p["plan"]
                    if k == "工作"
                    for c, d, _, _, j in q["plan"]
                    if j == "工作"
                )
            ]
            for q in rng.sample(peers, min(3, len(peers))):
                expose(q["id"], "同地工作")


def occupations(w, jobs):
    return [
        i
        for i in range(len(jobs))
        if (i < 36 or w.get("green_sector")) and i // 3 not in w.get("retired", [])
    ]


def morning(w, adults, t, choose, start, jobs):
    rng = random.Random(f"{w['seed']}/training/{w['day']}")
    open_return = w["cfg"].get("daily40")
    queue = []
    allowed = []
    for p in adults:
        if p["sick"]:
            if p["busy"] == t:
                choose(p, t, "居家休养", "病休，暂停现场活动", "健康")
                start(p, t, 360, "居家休养", "生活")
            continue
        if interrupted(p):
            if p.get("away") and p["busy"] == t:
                choose(p, t, "外出务工", "暂离本地劳动力市场，食宿在外地结算", "人口")
                start(p, t, 480, "外出务工", "生活", 0)
            continue
        if not p.get("displaced") or p.get("returned"):
            allowed.append(p)
            continue
        if p["busy"] != t:
            p["offers"] += 1
            p["missed"].append([t, "转岗服务", p["plan"][-1][2]])
        elif p["training"] < 3:
            queue.append(p)
        elif open_return:
            # A graduate can try again each morning until a shift actually ends.
            # Hiring and self-employment still use the ordinary work menu.
            if p["care"] >= 6 or p.get("last_class", 0) >= w["day"]:
                continue
            available = occupations(w, jobs)
            if p.get("work") not in available:
                # The solo fallback and equipment quote need a legal occupation.
                # Keep this separate from the queue's random tie breakers.
                fallback = random.Random(f"{w['seed']}/return/{p['id']}/{w['day']}")
                p["work"] = fallback.choice(available)
            allowed.append(p)
        elif w["matches"] > 0 and p["care"] < 6:
            w["matches"] -= 1
            p["work"] = rng.choice(occupations(w, jobs))
            allowed.append(p)
        else:
            choose(p, t, "求职", "已结业，订单缺口与未招满岗位不足或照护冲突", "转岗")
            start(p, t, 60, "寻找订单与面试", "生活", 0)
    rng.shuffle(queue)
    queue.sort(key=lambda p: p.get("last_class", 0))
    for index, p in enumerate(queue):
        if index < w["cfg"]["seats"] + (8 if active(w, "reform") else 0):
            choose(
                p,
                t,
                "转岗培训",
                f"已完成 {p['training']}/3 次，结业次日起可求职或自营"
                if open_return
                else f"已完成 {p['training']}/3 次，结业后才能匹配新岗位",
                "转岗",
            )
            start(p, t, 120, "转岗培训", "学习", 3)
        else:
            choose(p, t, "候补登记", "培训名额不足，继续等待", "转岗")
            start(p, t, 30, "排队登记", "生活", 3)
    return allowed


def metrics(w, people, adults):
    displaced = [p for p in adults if p.get("displaced")]
    returned = [p for p in displaced if p.get("returned")]
    return dict(
        displaced=len(displaced),
        unplaced=len(displaced) - len(returned),
        training=sum(p["training"] < 3 for p in displaced),
        reemployed=len(returned),
        returnDays=round(
            mean([p["returned"] - p["displaced"] for p in returned] or [0]), 1
        ),
        cases=w.get("new_cases", 0),
        sick=sum(bool(p.get("sick")) for p in people),
        schoolClosed=int(w.get("school_closed", False)),
        careHours=round(sum(p["minutes"].get("照护", 0) for p in adults) / 60, 1),
        sickAbsent=sum(bool(p.get("sick")) for p in adults),
        sickSupport=sum(p.get("support", 0) for p in adults),
    )
