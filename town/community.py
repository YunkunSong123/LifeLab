"""Multi-candidate consent and personally observed memory for offline model runs."""

import random
from collections import Counter

from . import engine
from .policy import Session


def circles(candidates, rng):
    """Symmetric exposure: every displayed candidate can select the viewer."""
    rng.shuffle(candidates)
    while len(candidates) >= 2:
        size = 3 if len(candidates) == 5 else min(4, len(candidates))
        yield candidates[:size]
        del candidates[:size]


def actions(p, peers):
    options = {}
    for index, peer in enumerate(peers):
        rel = p["links"].get(str(peer["id"]), {})
        count = rel.get("count", 0)
        description = f"{peer['name']}，见面{count}次"
        if count:
            description += f"，上次第{rel['last']}日"
        if rel.get("friend"):
            description += "，已互认"
            options[f"end{index}"] = f"结束与{peer['name']}的朋友关系"
        elif count:
            options[f"friend{index}"] = f"散步并提议与{peer['name']}成为朋友"
        options[f"meet{index}"] = "只散步：" + description
    return options


def record_day(w, p):
    """A fixed-size year-spanning ledger built only from this resident's own days."""
    day = w["day"]
    block = p.get("memory_block")
    if not block or block["to"] != day - 1:
        block = dict(
            start=day, to=day - 1, wages=0, sales=0, work=0, care=0, meals=0, meetings=0
        )
    block["to"] = day
    block["wages"] += p["paid"]
    block["sales"] += p["sales"]
    block["work"] += p["minutes"].get("工作", 0)
    block["care"] += p["minutes"].get("照护", 0)
    block["meals"] += p["meals"]
    block["meetings"] += int(p.get("meet") is not None)
    p["memory_block"] = block
    if day - block["start"] == 27:
        p["periods"] = (p.get("periods", []) + [block])[-40:]
        p["memory_block"] = None


def recall(p, slot):
    periods = p.get("periods", [])
    if not periods:
        return {}
    fields = {
        "work": ("wages", "sales", "work", "care"),
        "market": ("meals", "wages", "sales"),
        "social": ("meetings", "work", "care"),
    }[slot]
    names = dict(
        wages="工资",
        sales="销售",
        work="工作分钟",
        care="照护分钟",
        meals="餐数",
        meetings="见面次数",
    )
    # Offer one early and one recent disjoint block, without picking successes.
    selected = periods if len(periods) == 1 else (periods[0], periods[-1])
    return {
        f"第{b['start']}-{b['to']}日": {names[k]: b[k] for k in fields}
        for b in selected
    }


class CommunitySession(Session):
    """Opt-in extension. Legacy pilot and transcripts remain independent."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.metrics = Counter()

    def ask(self, w, p, minute, slot, menu, **facts):
        memory = recall(p, slot)
        if memory:
            facts["个人分期合计"] = memory
        return super().ask(w, p, minute, slot, menu, **facts)

    def remember(self, w):
        super().remember(w)
        for p in w["people"][: len(self.routes)]:
            if p["alive"]:
                record_day(w, p)

    def social(self, w, available, minute):
        rng = random.Random(f"circle/{w['seed']}/{w['day']}/{minute}")
        groups = {}
        key = f"{w['seed']}/{w['day']}/"
        for p in available:
            i = p["id"]
            if (
                i >= len(self.routes)
                or p["age"] < 18
                or p["care"] >= 5
                or p["energy"] < 18
                or key + str(i) + "/social" in self.used
            ):
                continue
            group = 0 if w["cfg"]["open_clubs"] else p["site"]
            groups.setdefault(group, []).append(p)
        proposals = {}
        rows = {}
        for group in groups.values():
            for circle in circles(group, rng):
                for p in circle:
                    i = p["id"]
                    peers = [q for q in circle if q is not p]
                    rng.shuffle(peers)
                    menu = actions(p, peers)
                    pick, message = self.ask(
                        w,
                        p,
                        minute,
                        "social",
                        menu,
                        规则="免费散步60分钟，双方选中才见面，双方都提议才成为朋友。可单方结束友谊。",
                    )
                    row = self.log[key + str(i) + "/social"]
                    rows[i] = row
                    self.metrics[f"menu{len(peers)}"] += 1
                    if pick != "pass":
                        proposals[i] = (peers[int(pick[-1])]["id"], pick[:-1], message)
        # Close all invitations before modifying any resident or sending a letter.
        for i, row in rows.items():
            with self.locks[i]:
                if row.get("withdrawn"):
                    proposals.pop(i, None)
                row["settled"] = True
        for i, (j, action, message) in proposals.items():
            p, q = w["people"][i], w["people"][j]
            if action == "end":
                for a, b in ((p, q), (q, p)):
                    engine.link(a, b)["friend"] = False
                self.metrics["ended"] += 1
                continue
            other = proposals.get(j)
            if i >= j or not other or other[0] != i or other[1] == "end":
                continue
            was = j in engine.friends(w, p)
            friend = was or (action == "friend" and other[1] == "friend")
            self.metrics["meetings"] += 1
            self.metrics["newFriends"] += int(friend and not was)
            for a, b, msg in ((p, q, message), (q, p, other[2])):
                engine.event(w, a, b, "social")
                engine.link(a, b)["friend"] = friend
                a.update(meet=b["id"], activity="散步", place=2)
                if msg:
                    b["letters"] = (
                        b.get("letters", []) + [[w["day"], a["name"], msg]]
                    )[-2:]
