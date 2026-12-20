"""Hypothetical job parameters for a controlled simulation, not labor market estimates."""

from collections import defaultdict
from dataclasses import dataclass
from random import Random

from .. import admit21, batch21, economy, engine


@dataclass(frozen=True)
class Job:
    interest: str
    start: int  # Percent of baseline output, before learning.
    growth: int  # Additional percentage points at full mastery.
    spread: int  # Symmetric variation in output, before rounding.
    energy: float  # Base energy spent per hour.
    pressure: float  # Mental load per hour before experience and repeated work.


# Name keys prevent a changed ordering of JOBS from silently moving a profile.
PROFILES = {
    "店员": Job("沟通", 96, 3, 6, 4.9, 1.6),
    "前台": Job("沟通", 92, 4, 4, 4.3, 1.9),
    "场馆管理员": Job("动手", 97, 3, 7, 5.1, 1.5),
    "烘焙师": Job("动手", 102, 5, 12, 5.5, 1.9),
    "机修工": Job("动手", 104, 6, 16, 5.7, 2.2),
    "裁缝": Job("创作", 95, 7, 8, 4.8, 1.8),
    "快递员": Job("户外", 104, 3, 14, 5.8, 2.1),
    "搬运工": Job("动手", 111, 2, 9, 6.3, 1.6),
    "跑腿员": Job("户外", 98, 2, 19, 5.4, 1.7),
    "插画师": Job("创作", 93, 9, 24, 4.4, 2.1),
    "译者": Job("分析", 96, 7, 10, 4.2, 2.4),
    "剪辑师": Job("创作", 101, 6, 16, 4.5, 2.5),
    "经纪人": Job("沟通", 106, 6, 28, 4.7, 2.8),
    "销售": Job("沟通", 102, 5, 23, 5.0, 2.4),
    "策展人": Job("分析", 97, 7, 18, 4.8, 2.2),
    "乐手": Job("创作", 94, 8, 21, 4.7, 1.8),
    "演员": Job("创作", 102, 6, 25, 5.2, 2.3),
    "喜剧演员": Job("沟通", 107, 5, 30, 4.9, 2.8),
    "果农": Job("户外", 105, 3, 14, 5.8, 1.6),
    "养蜂人": Job("户外", 101, 6, 22, 5.1, 2.2),
    "花农": Job("户外", 96, 5, 9, 5.1, 1.5),
    "托育员": Job("沟通", 100, 4, 5, 5.3, 2.2),
    "陪护员": Job("沟通", 105, 4, 7, 5.5, 2.5),
    "课后教师": Job("沟通", 98, 7, 8, 4.6, 2.1),
    "程序员": Job("分析", 101, 8, 21, 4.3, 2.8),
    "设计师": Job("创作", 98, 8, 23, 4.5, 2.3),
    "研究助理": Job("分析", 91, 9, 9, 4.4, 2.0),
    "摊主": Job("户外", 104, 3, 19, 5.6, 2.0),
    "咖啡师": Job("动手", 97, 5, 10, 5.2, 1.8),
    "书店主": Job("分析", 92, 4, 6, 4.4, 1.4),
    "摄影师": Job("户外", 100, 6, 20, 5.2, 2.0),
    "播客主": Job("创作", 95, 6, 25, 4.2, 2.2),
    "游戏作者": Job("创作", 103, 8, 30, 4.4, 2.9),
    "工匠": Job("动手", 101, 6, 12, 5.3, 2.1),
    "司机": Job("户外", 102, 3, 8, 4.7, 2.6),
    "厨师": Job("动手", 106, 5, 14, 5.6, 2.3),
    "光伏安装员": Job("动手", 108, 4, 17, 5.9, 2.1),
    "储能技师": Job("分析", 99, 7, 10, 4.9, 2.4),
    "电网调度员": Job("分析", 105, 6, 5, 4.3, 3.1),
}
JOBS = tuple(PROFILES[name] for name in engine.JOBS)
INDEX = {name: index for index, name in enumerate(engine.JOBS)}
INTERESTS = tuple(sorted({job.interest for job in JOBS}))


def interests(seed, routes):
    """Stratify a single randomized allocation by model. Routes never enter payoffs."""
    groups = defaultdict(list)
    for actor, route in enumerate(routes):
        groups[route].append(actor)
    rng = Random(f"interest49/{seed}")
    assigned = [None] * len(routes)
    for actors in groups.values():
        rng.shuffle(actors)
        choices = list(INTERESTS)
        rng.shuffle(choices)
        for index, actor in enumerate(actors):
            assigned[actor] = choices[index % len(choices)]
    return assigned


def prepare(w):
    if "interests49" not in w:
        routes = batch21.AgentSession(w["initial"], w["seed"], plan=admit21.plan21()).routes
        w["interests49"] = interests(w["seed"], routes)
    for p in w["people"]:
        if not p["alive"]:
            continue
        p.pop("shift49", None)
        if "interest49" not in p:
            actor = p["id"]
            if actor < w["initial"]:
                p["interest49"] = w["interests49"][actor]
            else:
                p["interest49"] = Random(f"interest49/{w['seed']}/{actor}").choice(INTERESTS)


def mastery(p, job):
    # Existing family-specific practice, courses, general skills and skill decay still apply.
    return min(1.0, economy.proficiency(p, job // 3) / 12)


def productivity(p, job):
    profile = JOBS[job]
    return (profile.start + profile.growth * mastery(p, job)) / 100


def labor_share(owner, worker=None):
    # Only the fraction attributable to labor in the engine's *expected* yield
    # earns the job premium. A new hire uses a tool but has unknown skills.
    labor = economy.BASE_OUTPUT
    if worker is not None:
        labor += min(0.35, economy.proficiency(worker, owner["work"] // 3) * 0.012)
    equipment = int(worker is None or owner["tool"] > 0)
    equipment += int(owner.get("upgraded", False)) + int(owner.get("lines", 0) > 0)
    return labor / (labor + equipment)


def output(w, p, owner, units):
    if units == 0:
        return 0
    # A separate draw for the same worker-day keeps the engine's production stream intact.
    rng = Random(f"output49/{w['seed']}/{w['day']}/{p['id']}")
    job = owner["work"]
    factor = productivity(p, job) * (1 + rng.uniform(-1, 1) * JOBS[job].spread / 100)
    change = units * labor_share(owner, p) * (factor - 1)
    return int(units + change + rng.random())


def conditions(p, job, hours):
    """Use only information available at the start of this shift."""
    profile = JOBS[job]
    week = p.get("week49", [])
    total = hours + sum(h for _, h in week)
    streak = 0
    for previous, _ in reversed(week):
        if previous != job:
            break
        streak += 1
    overtime = min(0.6, max(0, total - 42) / 28)
    repetition = max(0, streak - 2) / 16
    pressure = profile.pressure * (1 - 0.12 * mastery(p, job)) + overtime + repetition
    return round(hours * profile.energy, 2), round(hours * pressure, 2)


def complete(p, job, hours, energy, pressure, skill):
    """Apply achievement only to real output. Unsuccessful work still takes effort."""
    matched = JOBS[job].interest == p["interest49"]
    scale = min(1, hours / engine.HOURS[job // 3])
    reward = (2.4 * matched + 1.2 * skill) * scale if p["units"] else 0
    strain = 0.5 * max(0, pressure - 2 * hours + 0.32 * (energy - 5 * hours))
    strain += 0.06 * max(0, 30 - p["energy"]) * scale
    impulse = round(reward - strain, 2)
    p["impulse"] += impulse
    p["shift49"] = {
        "职业": engine.JOBS[job],
        "工时": hours,
        "基础耗能": energy,
        "工作精神负荷": pressure,
        "兴趣相符": matched,
        "实际产出": p["units"],
        "工作心情刺激": impulse,
    }


def settle(p):
    shift = p.get("shift49")
    if shift:
        job, hours = INDEX[shift["职业"]], shift["工时"]
        # engine.update_person halves drive and then adds 2 per hour of work.
        # Replace only the work portion, leaving care, commute and recovery unchanged.
        p["drive"] += 2 * (shift["工作精神负荷"] - 2 * hours)
    else:
        job, hours = None, 0
    if shift or p.get("week49"):
        p["week49"] = (p.get("week49", []) + [[job, hours]])[-6:]
