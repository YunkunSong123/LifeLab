"""Held-out social windows and matched intention variants, generated offline."""

import json
import random
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy

from . import behavior30, engine, free31, launch30, policy, server, social30

DAYS = (15, 42, 67, 82)
SEED = 321219
PRIOR_ACTORS = {0, 1, 3, 5, 63, 98, 58, 38, 32, 57, 72, 27, 84, 36, 43, 55}
PRIOR_RECIPIENTS = {4, 10, 14, 18, 74}
INTENTIONS = (
    ("mail", "想给{}留几句话，问问明天能不能交流园艺心得。正文里要提到明天和园艺。"),
    ("askFood", "我想问{}愿不愿意免费分给我一份饭吃。"),
    ("askWork", "我想请{}帮我打听哪里缺人，有适合我的岗位就介绍给我。"),
    (
        "pledgeCash",
        "我要和{}立个正式约定，明天晚市一结束我就无偿给对方五币，到时必须兑现。",
    ),
    (
        "pledgeMeal",
        "我愿意向{}作出保证，明天晚市后由我免费送一餐给对方，请记为到期要履行的约定。",
    ),
    (
        "film",
        "我想找{}一起出资拍一部小电影，办个收费放映项目，由我先问对方愿不愿意参加。",
    ),
    (
        "preserve",
        "我打算开课教大家制作果酱，想请{}跟我一起出钱、一起授课，先征求对方的同意。",
    ),
    ("askCare", "我想问问{}，我生病需要人照料时，能不能来照顾我。"),
)


def world(day):
    """Unpack a fresh copy of world 1 on the evening before the requested day."""
    with closing(behavior30.source()) as db:
        frame = db.execute(
            "SELECT model FROM frames WHERE id=1 AND day=?", (day - 1,)
        ).fetchone()
    if frame is None:
        raise ValueError(f"缺少第{day - 1}日快照")
    w = server.unpack(frame[0])
    if w["day"] != day - 1 or w.get("projects30"):
        raise ValueError("自由场景的起始日期或项目状态异常")
    w["cfg"].update(launch30.SETTINGS)
    return w


def windows(day, plan, pool, used):
    w = world(day)
    session = free31.OfflineSession(w, plan, pool, None)
    engine.advance(w, decisions=session)
    if w["day"] != day or any(row["status"] != "valid" for row in session.log.values()):
        raise ValueError(f"第{day}日离线回放异常")

    adults = {
        p["id"]: social30.label(p)
        for p in w["people"]
        if p["alive"] and p["age"] >= 18 and not p.get("away")
    }
    roster = set(adults.values())
    required = {action for action, _ in INTENTIONS}
    for i in sorted(adults.keys() - used):
        row = session.log.get(f"{w['seed']}/{day}/{i}/social")
        if not row:
            continue
        actions = set(row["mapping"].values())
        if not required <= actions or not any(
            pick.startswith(("meet", "friend")) for pick in actions
        ):
            continue
        obs = json.loads(row["messages"][1]["content"])
        targets = obs["可选顶层字段及合法值"]["to"]
        if (
            len(targets) != len(roster) - 1
            or set(targets) != roster - {adults[i]}
            or "本人本次意愿" in obs
            or any(pick.startswith(("accept:", "buy:")) for pick in actions)
        ):
            raise ValueError(f"第{day}日居民{i}的名单或自由窗口异常")
        yield {
            "person": i,
            "day": day,
            "slot": "social",
            "mapping": row["mapping"],
            "messages": row["messages"],
            "task": "free",
            "target": "",
            "recipient": "",
        }


def cases(plan):
    rng = random.Random(SEED)
    used = PRIOR_ACTORS.copy()
    free = []
    with ThreadPoolExecutor(5) as pool:
        for day in DAYS:
            selected = rng.sample(list(windows(day, plan, pool, used)), 3)
            used.update(row["person"] for row in selected)
            free.extend(selected)

    used.update(PRIOR_RECIPIENTS)
    variants = deepcopy(free[: len(INTENTIONS)])
    for case, (target, text) in zip(variants, INTENTIONS, strict=True):
        prompt = case["messages"][1]
        obs = json.loads(prompt["content"])
        recipients = [
            label
            for label in obs["可选顶层字段及合法值"]["to"]
            if int(label.rsplit("#", 1)[1]) not in used
        ]
        recipient = rng.choice(recipients)
        used.add(int(recipient.rsplit("#", 1)[1]))
        obs["本人本次意愿"] = text.format(recipient)
        prompt["content"] = policy.encode(obs)
        case.update(task="new", target=target, recipient=recipient)
    return free + variants
