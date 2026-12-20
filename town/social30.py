"""Direct correspondence, voluntary commitments and two-person service projects."""

import random
import re

from . import dialogue37, economy, engine, policy

DIRECT = {
    "mail": "写信（必填message）",
    "askFood": "请求赠餐",
    "askWork": "求助找工作",
    "askCare": "病中求助",
    "jobLead": "分享本人的用工消息，明日求职可参考",
    "pledgeMeal": "承诺明日晚市后赠一餐",
    "pledgeCash": "承诺明日晚市后赠5币",
    "film": "邀请合拍短片",
    "preserve": "邀请合办果酱教学",
}
PROJECTS = {"film": "短片放映", "preserve": "果酱教学"}
SIMPLE_MAIL = "社交表达"
RECIPIENT_FIELDS = ("to", "to2", "to3")
PAIR = ("meet", "friend", "home", "date", "child", "give", "refer")
INSTRUCTION = "定向通信不要求互选。"
RULES = (
    "见面须互选，双方约会两次才结伴，可单方解除。交友、约会、同住、育儿须双方同意。活动可填outing，"
    "只一人填则随对方，都不填则共同抽取免费活动，双方冲突只见面交谈。"
    "定向行动须填to，收信不代表同意。仅结构化承诺会自动履行，违约降信任。"
    "项目自邀约次日起3天内可接受，接受时各付1币，次日起3天内限售1份，"
    "外人自愿付4币，各分2币，未售不退款。"
)


def label(p):
    return f"{p['name']}#{p['id']}"


def remote(p):
    return p["sick"] or p["energy"] < 18 or p["care"] >= 5


def recipients(extras):
    if any(key.startswith("to") and key not in RECIPIENT_FIELDS for key in extras):
        raise ValueError("收件人字段只允许 to、to2、to3")
    names = []
    for index, field in enumerate(RECIPIENT_FIELDS):
        if field not in extras:
            continue
        name = extras[field]
        if index != len(names) or not isinstance(name, str) or not name.strip():
            raise ValueError("收件人须从 to 开始依次填写")
        if name in names:
            raise ValueError("同一次表达的收件人不能重复")
        names.append(name)
    return names


def validate(answer):
    pick = answer["pick"]
    names = recipients(answer)
    if (pick in DIRECT) != bool(names):
        raise ValueError("收件人不符合行动")
    if len(names) > 1 and pick != "mail":
        raise ValueError("只有普通社交表达可选择多位收件人")
    if pick == "mail" and not answer.get("message", "").strip():
        raise ValueError("信件缺少正文")
    if pick not in DIRECT and not pick.startswith(PAIR) and answer.get("message"):
        raise ValueError("该行动没有收件人")
    if not pick.startswith(PAIR) and "outing" in answer:
        raise ValueError("仅共同活动可选outing")


def _eligible(w, p):
    return {
        label(q): q
        for q in w["people"]
        if q["alive"] and q["age"] >= 18 and q is not p and not q.get("away")
    }


def menu_for(w, p, menu):
    simple = w["cfg"].get("simple38")
    if simple and not p["alive"]:
        menu.clear()
        return {}
    if remote(p):
        menu.clear()
    targets = list(_eligible(w, p))
    options = {} if remote(p) else {"outing": tuple(engine.ACTS)}
    if targets:
        options["to"] = targets
        if simple:
            options.update(to2=targets, to3=targets)
        for key, title in DIRECT.items():
            if simple and key == "mail":
                menu[key] = SIMPLE_MAIL
                continue
            if key == "jobLead" and not (w["cfg"].get("referral") and p["staff"]):
                continue
            if key in PROJECTS and (p["cash"] < 1 or remote(p)):
                continue
            if key in PROJECTS and (simple or w["cfg"].get("dialogue37")):
                blocked = dialogue37.blocked(w, p["id"], PROJECTS[key])
                if all(int(name.rsplit("#", 1)[1]) in blocked for name in targets):
                    continue
            menu[key] = title + "（填to）"
    if not remote(p):
        offers, sales = [], []
        for key, item in w.get("projects30", {}).items():
            if not item["day"] < w["day"] <= item["until"]:
                continue
            host, guest = item["team"]
            if simple and not all(w["people"][i]["alive"] for i in item["team"]):
                continue
            if item["status"] == "邀请" and guest == p["id"] and p["cash"] >= 1:
                offers.append(
                    (
                        "accept:" + key,
                        "接受"
                        + label(w["people"][host])
                        + "的"
                        + item["title"]
                        + "，各付1币",
                    )
                )
            if (
                item["status"] == "在售"
                and p["id"] not in item["team"]
                and p["cash"] >= 4
            ):
                sales.append(
                    (
                        "buy:" + key,
                        "付4币体验"
                        + label(w["people"][host])
                        + "团队的"
                        + item["title"]
                        + "，心情激励+3",
                    )
                )
        rng = random.Random(f"projects/{w['seed']}/{w['day']}/{p['id']}")
        for items in (offers, sales):
            rng.shuffle(items)
            menu.update(items[:4])
    return options


def present(view, w, p, obs):
    view.budget = None
    view.message_words = policy.UNLIMITED
    obs["本人"] = label(p)
    obs["本人状况"] = {
        "病休": bool(p["sick"]),
        "欠餐": p.get("mealDeficit", 0),
        "今天已吃": p["meals"],
        "工作": p["job"],
    }
    obs["来信"], remaining = inbox(p)
    config = w.get("cfg", {})
    simple = config.get("simple38")
    if simple or config.get("dialogue37"):
        dialogue37.annotate(w, p, obs)
    obs["未读信件或续页数"] = len(remaining)
    obs["本人对近期发信人的信任"] = {
        sender: p["links"].get(sender.rsplit("#", 1)[1], {}).get("t", 50)
        for _, sender, _, _ in obs["来信"]
    }
    obs["本人最近发出"] = p.get("sent30", [])[-2:]
    obs["合作与履约记录"] = p.get("notice30", [])[-5:]
    obs["待履约"] = [
        [
            item["due"],
            label(w["people"][item["actor"]]),
            label(w["people"][item["peer"]]),
            DIRECT[item["action"]],
        ]
        for item in w.get("pledges30", [])
        if p["id"] in (item["actor"], item["peer"])
    ]
    if simple:
        obs["简化社交"] = True
        obs.pop("_outbox37", None)
        obs["进行中的合作"] = [
            row
            for row in obs["进行中的合作"]
            if w["people"][int(row[0].rsplit("#", 1)[1])]["alive"]
        ]
        obs["提示"] = (
            "见面须互选，交友、约会、同住和育儿须双方同意。约会两次才结伴，可单方解除。"
            "承诺到期自动履行，违约降信任。项目次日起3天内可接受，成立各付1币，"
            "次日起3天内限售1份，售价4币平分，未售不退款。"
        )
        obs["通信规则"] = (
            "日常互动可向1至3位不同居民发送同一动作，可附心情。其他定向行动只选一人。"
            "送达不代表回复或同意。双方已有同类邀请或在售项目时不能重复邀请。"
        )
        view.messages[0]["content"] = (
            "你是青禾镇居民。根据本人处境和意愿自主选择。"
            + INSTRUCTION
            + "仅从给出的行动、对象和心情中选择。"
        )
        if config.get("invite39"):
            from . import invite39

            invite39.present(w, p, obs)
        return
    obs["提示"] = RULES
    from . import forms30

    forms30.annotate(view, obs)


def notice(w, people, result, **details):
    w["evidence"].append(
        dict(
            kind="socialResult",
            members=[p["id"] for p in people],
            result=result,
            **details,
        )
    )
    for p in people:
        if w.get("cfg", {}).get("simple38") and not p["alive"]:
            continue
        others = [label(q) for q in people if q is not p]
        p["notice30"] = (p.get("notice30", []) + [[w["day"], others, result]])[-5:]


def issue(w, p, q, text):
    if not text:
        return None
    if len(text.strip()) >= 12 and policy.fingerprint(text.strip()) in p.get(
        "received30", []
    ):
        return "与近期来信逐字相同"
    greeting = re.sub(
        r"^(?:(?:你好|您好|嗨|亲爱的|致)[，,！!：:\s]*)+", "", text.strip()
    )
    for person in w["people"]:
        name = person["name"]
        if name != q["name"] and re.match(
            re.escape(name) + r"(?=[，,。：:！!\s]|你好|您好)", greeting
        ):
            return "称呼与收件人不符"
        if name != p["name"] and re.search(
            r"(?:^|[，,。！!\s])(?:我是|我叫|署名[：:])"
            + re.escape(name)
            + r"(?=$|[，,。！!\s])",
            text,
        ):
            return "发件人身份不符"


def inbox(p):
    # Each window exposes one context-sized page. No unread tail is discarded.
    pending = list(p.get("unread30", []))
    page = []
    space = 1400
    while pending and len(page) < 4 and space > 0:
        day, sender, title, body = pending.pop(0)
        excerpt = body[:space]
        if len(body) > space:
            pending.insert(
                0, [day, sender, title.removesuffix("（续）") + "（续）", body[space:]]
            )
            excerpt += "…（后续下次显示）"
        page.append([day, sender, title, excerpt])
        space -= len(excerpt)
    return page or p.get("mail30", []), pending


def read_mail(p):
    if not p.get("unread30"):
        return
    page, p["unread30"] = inbox(p)
    p["mail30"] = page
    # Only previously visible letters can be copied. Simultaneous mail waits.
    p["received30"] = (
        p.get("received30", [])
        + [policy.fingerprint(body.strip()) for _, _, _, body in page if body]
    )[-12:]


def deliver(w, p, q, pick, text, choice):
    config = w.get("cfg", {})
    simple = config.get("simple38")
    title = DIRECT.get(pick, "邀约附信")
    if simple and (not p["alive"] or not q["alive"]):
        raise ValueError("已淘汰居民不能发送或接收社交行动")
    if simple and pick == "mail":
        from .simple38 import MOODS, SIGNALS

        action, separator, mood = text.partition(" · ")
        if action not in SIGNALS or (separator and mood not in MOODS):
            raise ValueError("社交表达仅限已选动作和可选心情")
        title = SIMPLE_MAIL
    if simple and pick != "mail" and text:
        raise ValueError("简化社交下其他行动不能附加表达")
    reason = None if simple else issue(w, p, q, text)
    if simple or config.get("dialogue37"):
        recent = dialogue37.recent(p, w["day"])
        if pick in PROJECTS and q["id"] in dialogue37.blocked(
            w, p["id"], PROJECTS[pick]
        ):
            reason = dialogue37.ACTIVE
        elif not simple and dialogue37.repeated(recent, label(q), text):
            reason = dialogue37.REPEAT
    if reason:
        choice["通信"] = "退回，" + reason
        w["evidence"].append(
            {"kind": "returned", "actor": p["id"], "peer": q["id"], "reason": reason}
        )
        return False
    q.setdefault("unread30", []).append([w["day"], label(p), title, text])
    if config.get("invite39"):
        p.setdefault("contacts39", {})[str(q["id"])] = w["day"]
    if config.get("balance43"):
        # Reading an inbox also updates contacts39. Only sending proves reciprocity.
        p.setdefault("lastSent43", {})[str(q["id"])] = w["day"]
        p_link = p["links"].get(str(q["id"]))
        q_link = q["links"].get(str(p["id"]))
        reciprocal = (
            p.get("partner") == q["id"]
            or q.get("lastSent43", {}).get(str(p["id"]), -999) >= w["day"] - 28
        )
        if p_link and q_link and p_link.get("friend") and q_link.get("friend") and reciprocal:
            p_link["last"] = q_link["last"] = w["day"]
    preview = text if len(text) <= 160 else text[:160] + "…（摘要）"
    if simple or config.get("dialogue37"):
        preview = "已送达"
        if not simple and text.strip():
            p["outbox37"] = recent + [[w["day"], label(q), dialogue37.digest(text)]]
    p["sent30"] = (p.get("sent30", []) + [[w["day"], label(q), title, preview]])[-2:]
    choice["通信"] = "已送达"
    w["evidence"].append(
        {
            "kind": "message",
            "actor": p["id"],
            "peer": q["id"],
            "action": pick,
            "text": text,
        }
    )
    return True


def refer(w, sender, recipient):
    if w.get("cfg", {}).get("balance43"):
        # Several firms may refer the same applicant. Each counts at most once.
        recipient.setdefault("leads43", []).append(sender["id"])
        w["evidence"].append(
            dict(kind="referral43", actor=sender["id"], peer=recipient["id"])
        )
    else:
        recipient["ref"] = sender["id"]


def direct(w, p, pick, text, choice):
    if pick not in DIRECT:
        return False
    if w.get("cfg", {}).get("simple38"):
        if not p["alive"]:
            raise ValueError("已淘汰居民不能发起社交行动")
        validate({**choice["extras"], "pick": pick, "message": text})
        names = recipients(choice["extras"])
        eligible = _eligible(w, p)
        # Resolve every recipient before touching any inbox.
        if any(name not in eligible for name in names):
            raise ValueError("收件人不在本次可选名单中")
        if pick == "mail":
            for name in names:
                deliver(w, p, eligible[name], pick, text, choice)
            choice["directReceipt"] = {
                "意向": SIMPLE_MAIL,
                "对象": names[0],
                "收件人": names,
                "表达": text,
                "结果": "已送达",
            }
            return True
    target = choice["extras"]["to"]
    q = w["people"][int(target.rsplit("#", 1)[1])]
    receipt = choice["directReceipt"] = {"意向": DIRECT[pick], "对象": target}
    if not deliver(w, p, q, pick, text, choice):
        receipt["结果"] = choice["通信"]
        return True
    receipt["结果"] = "已送达"
    if pick == "jobLead":
        refer(w, p, q)
        if w.get("cfg", {}).get("balance43"):
            receipt["已引荐"] = True
    elif pick.startswith("pledge"):
        w.setdefault("pledges30", []).append(
            {"actor": p["id"], "peer": q["id"], "due": w["day"] + 1, "action": pick}
        )
        receipt["到期日"] = w["day"] + 1
    elif pick in PROJECTS:
        key = f"{w['day']}-{p['id']}"
        w.setdefault("projects30", {})[key] = {
            "team": [p["id"], q["id"]],
            "title": PROJECTS[pick],
            "status": "邀请",
            "day": w["day"],
            "until": w["day"] + 3,
        }
        receipt["项目"] = key
    return True


def settle_promises(w):
    pending = []
    for item in w.get("pledges30", []):
        if item["due"] > w["day"]:
            pending.append(item)
            continue
        p, q = w["people"][item["actor"]], w["people"][item["peer"]]
        meal = item["action"] == "pledgeMeal"
        title = "赠餐" if meal else "赠5币"
        change = 0
        if any(not x["alive"] or x.get("away") for x in (p, q)):
            result = "取消，离镇或死亡"
        elif meal and q["pantry"] >= economy.PANTRY_CAPACITY:
            result = "取消，收件人满仓"
        elif (meal and p["pantry"] < 1) or (not meal and p["cash"] < 5):
            result, change = "违约，库存或余额不足", -6
        else:
            if meal:
                p["pantry"] -= 1
                q["pantry"] += 1
                p["meal_given"] = p.get("meal_given", 0) + 1
                q["meal_received"] = q.get("meal_received", 0) + 1
            else:
                engine.transfer(w, p, q, 5, "承诺赠款")
            result, change = "履约", 3
        if change:
            edge = engine.link(q, p)
            old = edge["t"]
            edge["t"] = engine.clip(old + change)
            change = edge["t"] - old
        notice(w, [p, q], label(p) + title + result, trustChange=change, **item)
    w["pledges30"] = pending


def project(w, p, pick, choice):
    if not pick.startswith(("accept:", "buy:")):
        return False
    action, key = pick.split(":", 1)
    item = w["projects30"][key]
    team = [w["people"][i] for i in item["team"]]
    if w.get("cfg", {}).get("simple38") and not all(x["alive"] for x in [p, *team]):
        raise ValueError("已淘汰居民不能参与或购买项目")
    title = item["title"]
    receipt = choice["directReceipt"] = {
        "意向": ("参与" if action == "accept" else "购买") + title,
        "项目": key,
    }
    if any(not x["alive"] or x.get("away") or remote(x) for x in team):
        receipt["结果"] = "成员暂不能参与"
    elif action == "accept" and item["status"] == "邀请" and p is team[1]:
        if any(x["cash"] < 1 for x in team):
            receipt["结果"] = "出资未凑齐"
        else:
            for member in team:
                engine.transfer(w, member, None, 1, "合作场地费")
            item.update(status="在售", day=w["day"], until=w["day"] + 3)
            receipt["结果"] = "已合作"
            notice(w, team, title + "各出资1币，明日起出售", project=key)
    elif (
        action == "buy"
        and item["status"] == "在售"
        and p not in team
        and p["cash"] >= 4
    ):
        for member in team:
            engine.transfer(w, p, member, 2, "项目分成")
        item["status"] = "售出"
        p["impulse"] += 3
        receipt["结果"] = "已付4币"
        notice(w, team, title + "售出，各得2币", project=key, buyer=p["id"])
    else:
        receipt["结果"] = "未成交"
    return True


def close_projects(w):
    projects = w.get("projects30", {})
    for key, item in list(projects.items()):
        if item["status"] == "售出":
            del projects[key]
        elif item["until"] <= w["day"]:
            team = [w["people"][i] for i in item["team"]]
            notice(w, team, item["title"] + item["status"] + "到期未成交", project=key)
            del projects[key]


def activity(w, p, q):
    left, right = p.get("outing"), q.get("outing")
    if left and right and left != right:
        return "见面交谈", "意见不同"
    if left or right:
        return left or right, "双方一致" if left and right else "一方提议"
    rng = random.Random(f"outing/{w['seed']}/{w['day']}/{p['id']}/{q['id']}")
    return rng.choice(
        ("散步", "观鸟", "阅读", "看日落", "棋赛", "合唱")
    ), "双方委托抽取"
