"""Deterministic adult cohort. All balances are integer town coins."""

import math
import random
from collections import defaultdict
from itertools import combinations

from .policy import digest, rule, validate

# title, shift start, duration, daily pay, produced units
JOBS = [
    ("面包学徒", 360, 360, 72, 6),
    ("仓管", 540, 480, 112, 10),
    ("餐厅服务", 720, 480, 112, 10),
    ("维修员", 600, 360, 138, 12),
    ("译员", 540, 240, 80, 7),
    ("剪辑师", 600, 360, 96, 8),
]
ACTIVITIES = {
    "chess": 0,
    "ball": 3,
    "film": 9,
    "music": 6,
    "reading": 0,
    "games": 2,
    "walk": 0,
    "craft": 5,
}
DEFAULT_EDGE = [
    0,
    50,
    50,
    0,
    0,
    False,
    0,
]  # familiar, liking, trust, conflict, voluntary days, nomination, last day


def rng(seed, *parts):
    return random.Random(":".join(map(str, (seed, *parts))))


def new_world(n, seed):
    if n < 4:
        raise ValueError("至少 4 名成年居民")
    people = {}
    cash = {name: 0 for name in ["housing", "food", "care", "bus", "venue"]}
    cash["buyer"] = 30000 * n  # finite institutional purchasing contract
    for i in range(n):
        name = f"p{i:03d}"
        r = rng(seed, name)
        owner = i % 5 == 0
        job = i % 6
        cash[name] = 100
        if owner:
            cash["shop" + name] = 30000
        people[name] = dict(
            role="owner" if owner else "worker",
            job=job,
            shop=f"shopp{i // 5 * 5:03d}",
            home=i // 10,
            interest=r.choice(list(ACTIVITIES)),
            social=round(r.random(), 2),
            parent=i % 7 == 2,
            memory=[],
            energy=80,
            mood=0,
            ties={},
            experience={},
            workdays=0,
            hire_days=0,
            referrals=[],
            satisfaction=[],
        )
    return dict(
        seed=seed,
        day=0,
        people=people,
        cash=cash,
        total=sum(cash.values()),
        bias_events=0,
        stock=0,
        friends=[],
        events_hash="",
        joins={},
        care_slots=max(1, n // 12),
    )


class Ledger:
    def __init__(self, balances):
        self.balances = balances
        self.entries = {}

    def pay(self, ref, source, target, amount):
        entry = [source, target, amount]
        if ref in self.entries:
            if self.entries[ref] != entry:
                raise ValueError("重复编号内容不同")
            return
        if type(amount) is not int or amount < 0 or self.balances[source] < amount:
            raise ValueError("余额不足或金额错误")
        self.balances[source] -= amount
        self.balances[target] += amount
        self.entries[ref] = entry


def catches(end, walk, departure):
    return end + walk <= departure


def calendar(job, activity):
    _, start, length, _, _ = JOBS[job]
    end = start + length
    slots = [
        (0, 330, "sleep"),
        (start - 30, start, "bus"),
        (start, end, "work"),
        (end, end + 30, "bus"),
    ]
    if activity != "rest":
        slots.append((1230, 1290, activity))
    slots.append((1290, 1440, "sleep"))
    result = []
    clock = 0
    for start, end, label in slots:
        if start < clock or end <= start:
            raise ValueError("时段冲突")
        if start > clock:
            result.append([clock, start, "free"])
        result.append([start, end, label])
        clock = end
    return result


def pair_id(a, b):
    return "|".join(sorted((a, b)))


def contact(person, other, day, kind, enjoyable=True):
    edge = person["ties"].setdefault(other, DEFAULT_EDGE.copy())
    if kind == "work":
        edge[0] = min(100, edge[0] + 4)
    elif kind == "social" and day != edge[6]:
        edge[0] = min(100, edge[0] + 6)
        edge[1] = max(0, min(100, edge[1] + (8 if enjoyable else -5)))
        edge[4] += 1
        edge[6] = day
        if edge[4] >= 2 and edge[1] >= 60 and edge[2] >= 50 and edge[3] < 20:
            edge[5] = True
        if edge[1] < 40 or edge[3] >= 40:
            edge[5] = False
    elif kind == "help":
        edge[2] = min(100, edge[2] + 8)


def social_pairs(w, day, mixed):
    groups = defaultdict(list)
    people = w["people"]
    for name in sorted(people):
        p = people[name]
        groups[0 if mixed else p["home"], 0 if mixed else p["job"] % 2].append(name)
    pairs = {}
    leftovers = []
    # Repeated meetings in a weekly club, reshuffle each week.
    for key, names in sorted(groups.items()):
        rng(w["seed"], "club", key, (day - 1) // 7).shuffle(names)
        if len(names) % 2:
            leftovers.append(names.pop())
        for a, b in zip(names[::2], names[1::2]):
            pairs[a], pairs[b] = b, a
    for a, b in zip(leftovers[::2], leftovers[1::2]):
        pairs[a], pairs[b] = b, a
    return pairs


def observation(w, name, other, day, care):
    p = w["people"][name]
    job = p["job"]
    cost = 18 if p["parent"] and job == 2 else 0
    # Care at work site. If no slot, swap to the equivalent early shift.
    if cost and not care:
        job, cost = 1, 0
    title, start, length, wage, _ = JOBS[job]
    base = dict(job=title, start=start, minutes=length, care=cost, net=wage - cost - 37)
    plans = {"A": dict(base, activity="rest")}
    if other:
        edge = p["ties"].get(other, DEFAULT_EDGE)
        activity = list(ACTIVITIES)[
            rng(w["seed"], day // 3, pair_id(name, other)).randrange(len(ACTIVITIES))
        ]
        fee = ACTIVITIES[activity]
        if w["cash"][name] >= cost + 37 + fee:
            plans["B"] = dict(
                base,
                activity=activity,
                fee=fee,
                liking=edge[1],
                trust=edge[2],
                conflict=edge[3],
                net=base["net"] - fee,
            )
    if p["referrals"] and not p["parent"] and p["role"] == "worker":
        alt = p["referrals"][0]
        title, start, length, wage, _ = JOBS[alt]
        plans["C"] = dict(
            job=title,
            start=start,
            minutes=length,
            care=0,
            net=wage - 37,
            activity="rest",
        )
    return dict(
        day=day,
        cash=w["cash"][name],
        energy=p["energy"],
        mood=p["mood"],
        interest=p["interest"],
        social=p["social"],
        recent=p["memory"][-3:],
        plans=plans,
    )


def bias(p, role, other, day):
    values = [
        val
        for peer, (when, val) in p["experience"].get(role, {}).items()
        if peer != other and day - when <= 90
    ]
    return sum(values) / (len(values) + 6) if len(values) >= 4 else 0


def step(w, arm="A", policy=rule, seats=()):
    """All observations precede any change. Caller owns snapshot persistence."""
    day = w["day"] + 1
    people = w["people"]
    seed = w["seed"]
    pairs = social_pairs(w, day, arm in ("B", "D"))
    late = [n for n, p in people.items() if p["parent"] and p["job"] == 2]
    late.sort()
    rng(seed, day, "care").shuffle(late)
    care = set(late[: w["care_slots"]])
    events = {}
    for name in sorted(people):
        peer = pairs.get(name)
        p = people[name]
        obs = observation(w, name, peer, day, name in care)
        label = f"{seed}/{arm}/{day}/{name}"
        scores = policy(obs, label) if name in seats else rule(obs)
        validate(scores, obs["plans"])
        adjustment = 0
        if peer and arm in ("C", "D"):
            adjustment = 0.5 * bias(p, people[peer]["role"], peer, day)
        keys = list(obs["plans"])
        weights = [
            math.exp((scores[k] / 100 + (adjustment if k == "B" else 0)) / 0.3)
            for k in keys
        ]
        choice = rng(seed, day, name, "action").choices(keys, weights)[0]
        events[name] = dict(
            plan=obs["plans"][choice],
            scores=scores,
            choice=choice,
            peer=peer,
            adjustment=adjustment,
            observation=digest(obs),
        )
    w["bias_events"] += sum(e["adjustment"] != 0 for e in events.values())
    book = Ledger(w["cash"])
    friends = set(w["friends"])
    work = defaultdict(list)
    referrals = defaultdict(list)
    stock_before = w["stock"]
    produced = 0
    output = defaultdict(int)
    for n, e in events.items():
        p = people[n]
        plan = e["plan"]
        peer = e["peer"]
        together = e["choice"] == "B" and events[peer]["choice"] == "B"
        activity = plan["activity"] if together else "rest"
        job = next(i for i, j in enumerate(JOBS) if j[0] == plan["job"])
        if e["choice"] == "C":
            p["job"] = job
        work[p["shop"]].append(n)
        e.update(together=together, calendar=calendar(job, activity))
        for target, amount in [
            ("care", plan["care"]),
            ("bus", 6),
            ("food", 11),
            ("housing", 20),
            ("venue", ACTIVITIES.get(activity, 0)),
        ]:
            book.pay(n + target, n, target, amount)
        book.pay(n + "wage", p["shop"], n, JOBS[job][3])
        produced += JOBS[job][4]
        output[p["shop"]] += JOBS[job][4]
        p["workdays"] += 1
        if p["role"] == "owner" and int(n[1:]) + 1 < len(people):
            p["hire_days"] += 1
        if together:
            enjoyable = rng(seed, day, n, "enjoy").random() < (
                0.95 if activity == p["interest"] else 0.78
            )
            contact(p, peer, day, "social", enjoyable)
            group = p["experience"].setdefault(people[peer]["role"], {})
            group[peer] = [day, int(enjoyable) - 0.78]
            if people[peer]["ties"].get(n, DEFAULT_EDGE)[5] and p["ties"][peer][5]:
                key = pair_id(n, peer)
                friends.add(key)
                w["joins"].setdefault(key, day)
        p["energy"] = min(
            100, max(0, p["energy"] + 10 - JOBS[job][2] // 60 - 5 * int(together))
        )
        impulse = 0
        if together:
            impulse = 10 if enjoyable else -8
        p["mood"] = round(p["mood"] * 0.5 + impulse, 2)
        p["memory"] = (
            p["memory"]
            + [
                dict(
                    day=day,
                    job=plan["job"],
                    activity=activity,
                    outcome="met" if together else "solo",
                )
            ]
        )[-3:]
        free = sum(end - start for start, end, kind in e["calendar"] if kind == "free")
        practice = sum(m["activity"] == p["interest"] for m in p["memory"])
        e["conditions"] = dict(
            rest=100,
            food=100,
            security=min(100, w["cash"][n] * 100 / (7 * 37)),
            connection=100 if together and enjoyable else 0,
            autonomy=min(100, free / 3),
            growth=min(100, practice * 50),
        )
        index = round(sum(e["conditions"].values()) / 6, 2)
        p["satisfaction"] = (p["satisfaction"] + [index])[-28:]
    for members in work.values():
        for a, b in combinations(members, 2):
            contact(people[a], b, day, "work")
            contact(people[b], a, day, "work")
    for n, p in people.items():
        for peer, edge in p["ties"].items():
            if edge[6] and (day - edge[6]) in (28, 56):
                edge[0] *= 0.9
                edge[1] = 50 + (edge[1] - 50) * 0.95
    for key in sorted(friends):
        a, b = key.split("|")
        for n, peer in [(a, b), (b, a)]:
            edge = people[n]["ties"][peer]
            if not edge[5] or day - edge[6] >= 56:
                friends.discard(key)
                break
            if rng(seed, day, n, peer, "news").random() < 0.08:
                referrals[n].append(people[peer]["job"])
    for n, p in people.items():
        p["referrals"] = referrals[n]
    sold = 0
    for shop, units in output.items():
        meals = len(work[shop])
        book.pay(shop + "meals", "food", shop, 11 * meals)
        quantity = min(units - meals, w["cash"]["buyer"] // 13)
        book.pay(shop + "sale", "buyer", shop, 13 * quantity)
        sold += quantity
    w["stock"] += produced - len(people) - sold
    if (
        w["stock"] < 0
        or sum(w["cash"].values()) != w["total"]
        or min(w["cash"].values()) < 0
    ):
        raise ValueError("账本不平")
    record = dict(
        day=day,
        arm=arm,
        events=events,
        ledger=book.entries,
        production=produced,
        sold=sold,
        opening=stock_before,
        closing=w["stock"],
        friend_count=len(friends),
    )
    w.update(
        day=day, friends=sorted(friends), events_hash=digest([w["events_hash"], record])
    )
    return record
