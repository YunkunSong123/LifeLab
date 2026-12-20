"""Explicit invitations, independent replies and scheduling at existing free times."""

import random

from . import engine, reply39, social30, social42, society

TITLES = {"meet": "见面", "friend": "交友", "date": "约会"}
TITLES43 = {**TITLES, "home": "同住", "child": "育儿"}
OUTCOMES = {
    "sent": "已发出，等对方回应",
    "accepted": "已接受",
    "declined": "已婉拒",
    "deferred": "暂缓",
    "expired": "到期未接受",
    "cancelled": "已取消",
    "unscheduled": "到期未能排期",
    "mutual": "双方互选",
    "met": "已经见面",
    "friends": "已成为朋友",
    "together": "已开始共同生活",
    "expecting": "已同意共同育儿",
}


def active_titles(w):
    return TITLES43 if w.get("cfg", {}).get("balance43") else TITLES


def eligible(person):
    return person["alive"] and person["age"] >= 18 and not person.get("away")


def compatible(w, item):
    p, q = parties(w, item)
    if p is q or not eligible(p) or not eligible(q):
        return False
    if item["action"] == "meet":
        return True
    return all(
        item["action"] in society.topics(w, left, right)
        for left, right in ((p, q), (q, p))
    )


def parties(w, item):
    return w["people"][item["actor"]], w["people"][item["peer"]]


def record(w, item, event, **details):
    if w["cfg"].get("balance42"):
        social42.record(w, item, event)
    row = {key: item[key] for key in ("id", "actor", "peer", "action")}
    w["evidence"].append(dict(row, kind="invite39", event=event, **details))
    a, b = parties(w, item)
    for person, other in ((a, b), (b, a)):
        if not person["alive"] or (event == "sent" and person is b):
            continue
        entry = [
            w["day"],
            social30.label(other),
            TITLES43[item["action"]],
            OUTCOMES[event],
        ]
        person["notices39"] = (person.get("notices39", []) + [entry])[-8:]


def clean(w, *, closing=False):
    """Cancel invalid parties before menus and again after relationship changes."""
    live = []
    for item in w.get("invites39", []):
        if not compatible(w, item):
            record(w, item, "cancelled", reason="资格失效")
        elif item["until"] < w["day"] + int(closing):
            record(w, item, "expired" if item["status"] == "pending" else "unscheduled")
        else:
            live.append(item)
    w["invites39"] = live


def page_contacts(p):
    if not p.get("unread30"):
        return []
    page, _ = social30.inbox(p)
    return [int(sender.rsplit("#", 1)[1]) for _, sender, _, _ in page]


def remember_page(w, p):
    for number in page_contacts(p):
        p.setdefault("contacts39", {})[str(number)] = w["day"]


def counterpart(item, number):
    if item["actor"] == number:
        return item["peer"]
    if item["peer"] == number:
        return item["actor"]
    return None


def extend_menu(w, p, peers, menu):
    """Only invitations can reach beyond the original circle. Never expand money actions."""
    if not eligible(p):
        return
    respect_refusal = w["cfg"].get("balance42")
    titles = active_titles(w)
    if respect_refusal:
        social42.expire(w, p)
    number = p["id"]
    blocked = set()
    for item in w.get("invites39", []):
        other = counterpart(item, number)
        if other is None:
            continue
        blocked.add(other)
        if item["actor"] == number or item["status"] == "accepted":
            name = social30.label(w["people"][other])
            menu["withdraw:" + item["id"]] = (
                f"取消与{name}的{TITLES43[item['action']]}邀约"
            )
    for key in list(menu):
        if key.rstrip("0123456789") in titles:
            del menu[key]
    seen = {q["id"] for q in peers}
    contacts = {
        int(i) for i, day in p.get("contacts39", {}).items() if w["day"] - day <= 7
    }
    contacts.update(page_contacts(p))
    contacts.update(
        int(i) for i, link in p["links"].items() if link["count"] or link["friend"]
    )
    if w["cfg"].get("balance43") and p.get("partner") is not None:
        contacts.add(p["partner"])
    for i in sorted(contacts - seen - {number}):
        q = w["people"][i]
        if eligible(q):
            peers.append(q)
    for pos, q in enumerate(peers):
        if q["id"] in blocked or not eligible(q):
            continue
        for key, title in society.topics(w, p, q).items():
            if key in titles:
                if respect_refusal and social42.cooling(w, p, q["id"], key):
                    continue
                menu[key + str(pos)] = (
                    f"{title} · {society.describe(p, q)}（#{q['id']}）"
                )


def present(w, p, obs):
    obs["邀约规则"] = (
        "可邀约同组居民、近期联系者或熟人。见面、交友和约会可跨组。"
        "双方同次互选同项即同意，否则由对方在随后两天内回应。"
        "已见过的人可交友，接受就成为朋友。约会限符合条件的朋友，实际约会两次才结伴。"
        "同意见面或约会后，在同意当日或次日双方共同空闲时安排，每人每天最多一次，"
        "不能排期就失效。已发出或已约好的邀约可撤销。回应独立于本次主动行动。"
    )
    if w["cfg"].get("balance43"):
        obs["邀约规则"] = (
            "可邀约同组居民、近期联系者或熟人。见面、交友、约会、同住和育儿均可跨组或跨日回应。"
            "双方同次互选同项即同意，否则由对方在随后两天内回应。"
            "已见过的人可交友，接受即成为朋友。约会限符合条件的朋友，实际约会两次才结伴。"
            "伴侣间可发出同住或育儿邀约，对方接受即生效，无需另行排期。"
            "同意见面或约会后，在同意当日或次日双方共同空闲时安排，每人每天最多一次，"
            "不能排期就失效。已发出或已约好的邀约可撤销。回应独立于本次主动行动。"
            "向朋友赠送5币或提供工作引荐经确认后立即生效，无需同时见面。"
            "对方婉拒后，当天不能向同一人再发同类邀约。见面次日可再邀，"
            "交友、约会、同住和育儿还需等满随后7天。"
            "仍可正常交流，对方也可主动邀请你，双方重新同意后限制解除。"
        )
    elif w["cfg"].get("balance42"):
        obs["邀约规则"] += (
            "对方婉拒后，当天不能向同一人再发同类邀约。见面次日可再邀，"
            "交友和约会还需等满随后7天。"
            "仍可正常交流，对方也可主动邀请你，双方重新同意后限制解除。"
        )
    obs["提示"] = obs["提示"].replace("见面须互选，", "")
    obs["最近邀约结果"] = p.get("notices39", [])[-5:]
    pending, active = [], []
    for item in w.get("invites39", []):
        other = counterpart(item, p["id"])
        if other is None:
            continue
        label = social30.label(w["people"][other])
        title = TITLES43[item["action"]]
        if item["status"] == "accepted" or item["actor"] == p["id"]:
            status = "已约好" if item["status"] == "accepted" else "等对方回应"
            active.append([label, title, status, item["until"]])
        elif item["day"] < w["day"]:
            link = p["links"].get(str(other), {})
            pending.append(
                {
                    "编号": other,
                    "发起人": label,
                    "类型": title,
                    "提出日": item["day"],
                    "截止日": item["until"],
                    "见面次数": link.get("count", 0),
                    "朋友": bool(link.get("friend")),
                    "活动": item.get("outing") or "未指定",
                }
            )
    random.Random(f"reply/{w['seed']}/{w['day']}/{p['id']}").shuffle(pending)
    obs["待回应邀约"] = pending
    obs["当前邀约及截止日"] = active


def agree(w, item, outcome):
    record(w, item, outcome)
    if item["action"] == "friend":
        p, q = parties(w, item)
        for left, right in ((p, q), (q, p)):
            engine.link(left, right).update(friend=True, last=w["day"])
        record(w, item, "friends")
        return
    if item["action"] == "home":
        p, q = parties(w, item)
        if p["partner"] == q["id"] and q["partner"] == p["id"]:
            p["together"] = q["together"] = True
            engine.link(p, q)["last"] = engine.link(q, p)["last"] = w["day"]
            engine.note(w, p, f"与{q['name']}开始共同生活", "家庭", q)
            record(w, item, "together")
        return
    if item["action"] == "child":
        p, q = parties(w, item)
        if society.can_parent(w, p, q):
            p["expect"] = q["expect"] = w["day"] + max(
                7, round(w["cfg"]["year"] * 0.75)
            )
            engine.link(p, q)["last"] = engine.link(q, p)["last"] = w["day"]
            engine.note(
                w, p, f"双方同意育儿，预计第{p['expect']}天迎接孩子", "家庭", q
            )
            record(w, item, "expecting")
        return
    item.update(status="accepted", accepted=w["day"], until=w["day"] + 1)
    w["invites39"].append(item)


def process_replies(w, proposals, session):
    rows = {}
    for i in proposals:
        if session and i < len(session.routes):
            row = session.log[f"{w['seed']}/{w['day']}/{i}/social"]
            rows[i] = reply39.decisions(row)
    withdrawals = {}
    for i, (pick, _, _, _) in proposals.items():
        if pick.startswith("withdraw:"):
            withdrawals.setdefault(pick.split(":", 1)[1], []).append(i)
    previous = w["invites39"]
    w["invites39"] = []
    for item in previous:
        actor, peer = item["actor"], item["peer"]
        owners = withdrawals.pop(item["id"], [])
        if owners:
            allowed = {actor, peer} if item["status"] == "accepted" else {actor}
            if not set(owners) <= allowed:
                raise ValueError("无权撤销该邀约")
            record(w, item, "cancelled", reason="主动撤销", by=owners)
        elif not compatible(w, item):
            record(w, item, "cancelled", reason="资格失效")
        elif item["status"] == "accepted" or item["day"] >= w["day"]:
            w["invites39"].append(item)
        else:
            answer = rows.get(peer, {}).get(actor)
            if answer == "接受":
                agree(w, item, "accepted")
            elif answer == "婉拒":
                record(w, item, "declined")
            else:
                if answer == "暂缓":
                    record(w, item, "deferred")
                w["invites39"].append(item)
    if withdrawals:
        raise ValueError("撤销的邀约不存在")
    for pick, _, _, event in proposals.values():
        if pick.startswith("withdraw:"):
            event["directReceipt"] = {
                "意向": "撤销邀约",
                "邀约": pick.split(":", 1)[1],
                "结果": "已取消",
            }


def create(w, i, j, action, choice):
    return {
        "id": f"{w['day']}-{i}",
        "day": w["day"],
        "actor": i,
        "peer": j,
        "action": action,
        "status": "pending",
        "until": w["day"] + 2,
        "outing": choice["extras"].get("outing"),
    }


def receipt(w, item, choice, target, result):
    choice["directReceipt"] = {
        "意向": TITLES43[item["action"]],
        "对象": social30.label(w["people"][target]),
        "邀约": item["id"],
        "结果": result,
    }


def fits(w, p, q, t):
    title, _ = social30.activity(w, p, q)
    duration = 90 if title in ("电影", "露天电影", "音乐节", "戏剧") else 60
    return t + duration <= min(p["bedtime"], q["bedtime"], 1170 if t == 1080 else 1440)


def issue(w, proposals, matches, t):
    titles = active_titles(w)
    if w["cfg"].get("balance42"):
        for i, (j, action, _) in matches.items():
            if action in titles and social42.cooling(w, w["people"][i], j, action):
                raise ValueError("婉拒冷却期内不能再次向同一人提出同类邀约")
    handled = set()
    for i, (j, action, message) in matches.items():
        if i in handled:
            continue
        reverse = matches.get(j)
        mutual = reverse is not None and reverse[0] == i
        if mutual and (action not in titles or reverse[1] not in titles):
            # Legacy bilateral actions (gifts, introductions and household decisions)
            # still need two simultaneous selections and their existing authorizations.
            non_meet = titles.keys() - {"meet"}
            if action in non_meet or reverse[1] in non_meet:
                if action not in titles:
                    continue
            else:
                left, right = sorted((i, j))
                if not fits(w, w["people"][left], w["people"][right], t):
                    handled.update((i, j))
                    continue
                society.settle_pair(
                    w,
                    w["people"][left],
                    w["people"][right],
                    matches[left][1:],
                    matches[right][1:],
                )
                handled.update((i, j))
                continue
        if action not in titles:
            continue
        choice = proposals[i][3]
        item = create(w, i, j, action, choice)
        if not compatible(w, item):
            receipt(w, item, choice, j, "资格已变化，未发出")
            continue
        if mutual and reverse[1] == action:
            item["otherOuting"] = proposals[j][3]["extras"].get("outing")
            agree(w, item, "mutual")
            result = {
                "friend": "已成为朋友",
                "home": "已开始共同生活",
                "child": "已同意共同育儿",
            }.get(action, "已互选，等待排期")
            receipt(w, item, choice, j, result)
            receipt(w, item, proposals[j][3], i, result)
            handled.update((i, j))
        else:
            w["invites39"].append(item)
            record(w, item, "sent", until=item["until"])
            receipt(w, item, choice, j, "已发出，等对方回应")


def schedule(w, available, t):
    # Scheduling consumes a physical slot only. No extra decision window is created.
    free = {
        p["id"]
        for p in available
        if eligible(p)
        and not social30.remote(p)
        and p["meet"] is None
        and not p.get("care_left")
        and p.get("busy", t) == t
    }
    waiting = [item for item in w["invites39"] if item["status"] == "accepted"]
    rng = random.Random(f"appointments/{w['seed']}/{w['day']}/{t}")
    rng.shuffle(waiting)
    waiting.sort(key=lambda item: item["accepted"])
    for item in waiting:
        i, j = item["actor"], item["peer"]
        if i not in free or j not in free or not compatible(w, item):
            continue
        p, q = parties(w, item)
        old = p.get("outing"), q.get("outing")
        p["outing"], q["outing"] = item.get("outing"), item.get("otherOuting")
        try:
            if not fits(w, p, q, t):
                continue
            action = (item["action"], "")
            society.settle_pair(w, p, q, action, action)
        finally:
            for person, previous in zip((p, q), old, strict=True):
                if previous is None:
                    person.pop("outing", None)
                else:
                    person["outing"] = previous
        if p.get("meet") != j or q.get("meet") != i:
            raise ValueError("邀约排期与实际见面不符")
        free.difference_update((i, j))
        record(w, item, "met", time=t)
        w["invites39"].remove(item)


def resolve(w, available, t, proposals, matches, session):
    process_replies(w, proposals, session)
    issue(w, proposals, matches, t)
    schedule(w, available, t)
    clean(w, closing=t == 1230)


def supplement(w, p, choice, detail):
    receipts = []
    for event in w["evidence"]:
        if event["kind"] != "invite39" or p["id"] not in (
            event["actor"],
            event["peer"],
        ):
            continue
        op = event["event"]
        if op == "sent" and event["peer"] == p["id"]:
            continue
        receipts.append([event["id"], TITLES43[event["action"]], OUTCOMES[op]])
        if detail.get("邀约") == event["id"] and op in (
            "met",
            "friends",
            "together",
            "expecting",
            "cancelled",
        ):
            detail["结果"] = OUTCOMES[op]
    if receipts:
        detail["邀约动态"] = receipts
