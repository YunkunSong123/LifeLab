"""Offline social windows with payable choices, without a suggested decision."""

import json
from concurrent.futures import ThreadPoolExecutor

from . import engine, free31, scenes32, social30, society

# Each row fixes two residents who can meet, two project hosts and a selling team.
# The two residents have distinct invitations and can compete for the same sale.
SCENES = {
    21: ((21, 29), (6, 7), (11, 15)),
    52: ((66, 99), (10, 12), (16, 35)),
    76: ((25, 75), (31, 34), (42, 47)),
}
DAYS = tuple(SCENES)


def world(day):
    """Return a fresh prior-evening branch with no changes to the stored world."""
    pair, hosts, sellers = SCENES[day]
    w = scenes32.world(day)
    club = f"{day - 1}-{pair[0]}"
    if club in w["clubs"] or any(w["people"][i].get("club") for i in pair):
        raise ValueError("测试居民已有社团")
    w["clubs"][club] = {"name": society.GROUPS[0], "members": list(pair), "votes": []}
    projects = w["projects30"] = {}
    for i, peer, host, kind in zip(
        pair, reversed(pair), hosts, ("film", "preserve"), strict=True
    ):
        p = w["people"][i]
        p["club"] = club
        link = engine.link(p, w["people"][peer])
        link.update(friend=True, count=max(1, link["count"]), last=day - 2)
        projects[f"{day - 1}-{host}"] = {
            "team": [host, i],
            "title": social30.PROJECTS[kind],
            "status": "邀请",
            "day": day - 1,
            "until": day + 2,
        }
    # The team accepted yesterday, one day after the invitation that set its ID.
    projects[f"{day - 2}-{sellers[0]}"] = {
        "team": list(sellers),
        "title": social30.PROJECTS["film"],
        "status": "在售",
        "day": day - 1,
        "until": day + 2,
    }
    return w


def cases(plan):
    result = []
    required = {"pass", "mail", "pledgeCash", "pledgeMeal", "film", "preserve", "vote"}
    with ThreadPoolExecutor(5) as pool:
        for day, (pair, hosts, sellers) in SCENES.items():
            w = world(day)
            session = free31.OfflineSession(w, plan, pool, None)
            engine.advance(w, decisions=session)
            if w["day"] != day or any(
                row["status"] != "valid" for row in session.log.values()
            ):
                raise ValueError(f"第{day}日离线回放异常")
            for i, host in zip(pair, hosts, strict=True):
                row = session.log[f"{w['seed']}/{day}/{i}/social"]
                actions = set(row["mapping"].values())
                obs = json.loads(row["messages"][1]["content"])
                if (
                    not required <= actions
                    or f"accept:{day - 1}-{host}" not in actions
                    or f"buy:{day - 2}-{sellers[0]}" not in actions
                    or not any(pick.startswith("give") for pick in actions)
                    or "本人本次意愿" in obs
                ):
                    raise ValueError(f"第{day}日居民{i}的社交菜单异常")
                result.append(
                    {
                        "day": day,
                        "person": i,
                        "messages": row["messages"],
                        "mapping": row["mapping"],
                        "slot": "social",
                    }
                )
    return result
