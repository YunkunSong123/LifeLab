"""Read-only social settlement audit across consecutive, fully closed days."""

import json
from collections import Counter, defaultdict
from functools import partial

from . import economy, social30

PLEDGES = {"pledgeCash": "赠5币", "pledgeMeal": "赠餐"}
DIRECT = PLEDGES.keys() | social30.PROJECTS.keys()
LABELS = ("承诺赠款", "合作场地费", "项目分成", "朋友互助", "社团共同活动")


def compare(errors, day, check, expected, actual, **context):
    if expected != actual:
        errors.append(
            {
                "day": day,
                "check": check,
                "expected": expected,
                "actual": actual,
                **context,
            }
        )


def orders(world, log, check):
    """Read actual choices separately from rejected drafts and failed deliveries."""
    day = world["day"]
    letters = defaultdict(list)
    choices = {}
    for e in world["evidence"]:
        if e["kind"] in ("message", "returned"):
            letters[e["actor"]].append(e)
        if e["kind"] == "choice" and e["slot"] == "social":
            check("重复社交选择", False, e["actor"] in choices, actor=e["actor"])
            choices[e["actor"]] = e
    for actor, e in choices.items():
        row = log.get(f"{world['seed']}/{day}/{actor}/social", {})
        record = row.get("confirmation33") or {}
        draft = json.loads(record.get("draft", "{}"))
        pick = e["pick"]
        action = row.get("mapping", {}).get(draft.get("pick"), pick)
        if action not in DIRECT and not action.startswith(
            ("accept:", "buy:", "give", "vote")
        ):
            continue
        checks = record.get("checks", [])
        decision = checks[0]["decision"] if checks else None
        receipt = row.get("receipt", e.get("directReceipt", {}))
        result = receipt.get("结果")
        item = {
            "day": day,
            "actor": actor,
            "action": action,
            "decision": decision,
            "result": result,
        }
        if e.get("source") != "rule":
            check("交易核准次数", 1, len(checks), actor=actor)
            check("最终决定", pick, row.get("result", [None])[0], actor=actor)
            check(
                "授权与执行",
                action if decision == "确认" else "pass",
                pick,
                actor=actor,
            )
            check("回执日期", day, receipt.get("日"), actor=actor)
            check(
                "社交复核回执", e.get("交易复核"), receipt.get("交易复核"), actor=actor
            )
            if "directReceipt" in e:
                check(
                    "交易回执", {"日": day, **e["directReceipt"]}, receipt, actor=actor
                )
        if action in DIRECT:
            target = draft.get("to") or e["extras"].get("to")
            peer = next(
                (p["id"] for p in world["people"] if social30.label(p) == target), None
            )
            item["peer"] = peer
            check("收件人存在", True, peer is not None, actor=actor, target=target)
            if peer is None:
                yield item
                continue
            if pick != "pass":
                check("收件人", target, e["extras"].get("to"), actor=actor)
                check("收件人回执", target, receipt.get("对象"), actor=actor)
        elif ":" in action:
            item["project"] = action.split(":", 1)[1]
        if pick == "pass":
            check("撤回后投递", [], letters[actor], actor=actor)
        elif action in DIRECT:
            check("投递次数", 1, len(letters[actor]), actor=actor)
            if letters[actor]:
                message = letters[actor][0]
                check("投递对象", peer, message["peer"], actor=actor)
                if message["kind"] == "message":
                    check("投递行动", action, message.get("action"), actor=actor)
                    if draft:
                        check(
                            "原文完整",
                            True,
                            draft.get("message", "") == message["text"],
                            actor=actor,
                        )
                    check("投递回执", "已送达", result, actor=actor)
                    item["delivered"] = True
                    if action in PLEDGES:
                        check("承诺到期日", day + 1, receipt.get("到期日"), actor=actor)
                    else:
                        item["project"] = f"{day}-{actor}"
                        check(
                            "邀请编号",
                            item["project"],
                            receipt.get("项目"),
                            actor=actor,
                        )
                else:
                    check("退回回执", "退回，" + message["reason"], result, actor=actor)
        elif ":" in action:
            check("接受或购买项目", item["project"], receipt.get("项目"), actor=actor)
        elif action.startswith("give"):
            item["peer"] = e["peers"][int(action[4:])][0]
            item["paid"] = receipt.get("赠送支出", 0)
            if item["paid"] and world["cfg"].get("balance43"):
                target = social30.label(world["people"][item["peer"]])
                check("立即赠款对象", target, receipt.get("对象"), actor=actor)
        yield item
    for actor, messages in letters.items():
        for message in messages:
            if message.get("action") in DIRECT:
                check(
                    "无对应选择的投递",
                    message["action"],
                    choices.get(actor, {}).get("pick"),
                    actor=actor,
                )


def new_pledge(day, actor, peer, action):
    return {
        "day": day,
        "actor": actor,
        "peer": peer,
        "action": action,
        "due": day + 1,
        "status": "未到期",
        "cash": 0,
        "meals": 0,
    }


def meal_accounts(before, world, due, check):
    """Meal aid shares counters with pledges. Eating is a separate inventory outflow."""
    given, received = Counter(), Counter()
    for e in world["evidence"]:
        if e["kind"] == "mealAid":
            given[e["source"]] += e["portions"]
            received[e["target"]] += e["portions"]
    involved = set()
    for item in due:
        involved.update((item["actor"], item["peer"]))
        given[item["actor"]] += item["meals"]
        received[item["peer"]] += item["meals"]
    accounts = {}
    available = {}
    family = world.get("market", {}).get("familyMeals", 0)
    family_totals = Counter()
    for p in world["people"]:
        i = p["id"]
        if not p["alive"] or i >= len(before["people"]):
            continue
        out, incoming = p.get("meal_given", 0), p.get("meal_received", 0)
        if i not in involved and not (out or incoming or given[i] or received[i]):
            continue
        for name, total, known in (
            ("转出", out, given[i]),
            ("收到", incoming, received[i]),
        ):
            family_totals[name] += total - known
            check(
                "餐食" + name,
                True,
                0 <= total - known <= family,
                actor=i,
                counted=total,
                identified=known,
            )
        opening = before["people"][i]["saved_food"]
        stocked = economy.SERVINGS_PER_UNIT * p["food"]
        local = p["local_meals"]
        check(
            "餐柜守恒",
            opening + stocked + incoming - out - local,
            p["saved_food"],
            actor=i,
        )
        accounts[i] = {
            "opening": opening,
            "stocked": stocked,
            "received": incoming,
            "given": out,
            "localMealsEaten": local,
            "totalMealsEaten": p["meals"],
            "closing": p["saved_food"],
        }
        if "plan" in p and not p.get("away"):
            # At 19:30 the clock finishes earlier meals, stocks the pantry,
            # settles household transfers and promises, then aid and dinner.
            early = sum(
                end <= 1170 and category == "用餐"
                for _, end, _, _, category in p["plan"]
            )
            ate_before = min(opening, early)
            family_net = incoming - received[i] - (out - given[i]) if family else 0
            available[i] = opening - ate_before + stocked + family_net
            accounts[i]["afterSettlementMealsEaten"] = local - ate_before
            check("晚市前餐数", True, local >= ate_before, actor=i)
    for name in ("转出", "收到"):
        check("家庭分餐" + name, family, family_totals[name])
    # Apply in registration order. A person can receive food before making
    # their own promised transfer, or have the last free space filled first.
    for item in due:
        a, b = item["actor"], item["peer"]
        item["actorFood"] = accounts.get(a)
        item["peerFood"] = accounts.get(b)
        if a not in available or b not in available:
            continue
        item.update(actorBefore=available[a], peerBefore=available[b])
        if available[b] >= economy.PANTRY_CAPACITY:
            result = "取消，收件人满仓"
        elif available[a] < 1:
            result = "违约，库存或余额不足"
        else:
            result = "履约"
            available[a] -= 1
            available[b] += 1
        check("晚市后按序赠餐", result, item["result"], actor=a, peer=b)


def settle_pledges(before, world, pending, expected, check):
    day = world["day"]
    notices = defaultdict(list)
    for e in world["evidence"]:
        if e["kind"] == "socialResult" and e.get("action") in PLEDGES:
            notices[e["actor"], e["peer"], e["action"], e["due"]].append(e)
    meals_due = []
    for item in pending:
        if item["due"] > day:
            continue
        a, b, action = item["actor"], item["peer"], item["action"]
        events = notices.pop((a, b, action, day), [])
        check("到期结算次数", 1, len(events), actor=a, peer=b, action=action)
        if not events:
            item["status"] = "缺少结果"
            continue
        event = events[0]
        p, q = world["people"][a], world["people"][b]
        check("履约双方", [a, b], event["members"], actor=a)
        result = event["result"].removeprefix(social30.label(p) + PLEDGES[action])
        status = result.split("，", 1)[0]
        change = event.get("trustChange")
        item.update(status=status, settledDay=day, result=result, trustChange=change)
        away = any(not x["alive"] or x.get("away", False) for x in (p, q))
        check("离镇或死亡取消", away, result == "取消，离镇或死亡", actor=a, peer=b)
        if action == "pledgeMeal":
            meals_due.append(item)
        if status == "履约":
            if action == "pledgeCash":
                expected.append((a, b, 5, "承诺赠款"))
                item["cash"] = 5
            else:
                item["meals"] = 1
        elif status == "取消" and not away:
            check(
                "满仓取消",
                ("pledgeMeal", "取消，收件人满仓"),
                (action, result),
                actor=a,
            )
        elif status != "取消":
            check("违约结果", "违约，库存或余额不足", result, actor=a)
        bounds = {"履约": (0, 3), "违约": (-6, 0)}.get(status, (0, 0))
        check(
            "信任变动",
            True,
            isinstance(change, (int, float)) and bounds[0] <= change <= bounds[1],
            actor=a,
            change=change,
        )
    for key, events in notices.items():
        check("无到期承诺的结算", 0, len(events), pledge=key)
    meal_accounts(before, world, meals_due, check)
    keys = ("actor", "peer", "action", "due")
    registered = [{k: x[k] for k in keys} for x in pending if x["due"] > day]
    check("日末承诺登记", registered, world.get("pledges30", []))


def settle_projects(world, projects, actions, expected, check):
    day = world["day"]
    notices = Counter()
    for attempt in actions:
        action, actor = attempt["action"], attempt["actor"]
        if attempt.get("delivered") and action in social30.PROJECTS:
            key = attempt["project"]
            projects[key] = {
                "id": key,
                "day": day,
                "team": [actor, attempt["peer"]],
                "title": social30.PROJECTS[action],
                "status": "邀请",
                "until": day + 3,
            }
        if not action.startswith(("accept:", "buy:")) or attempt["decision"] not in (
            None,
            "确认",
        ):
            continue
        key = attempt["project"]
        item = projects.get(key)
        check("项目存在", True, bool(item), project=key)
        if not item:
            continue
        team, title = item["team"], item["title"]
        accepts = action.startswith("accept:")
        result = attempt["result"]
        check(
            "项目参与身份",
            True,
            actor == team[1] if accepts else actor not in team,
            project=key,
            actor=actor,
        )
        check(
            "项目有效期",
            True,
            item.get("acceptedDay", item["day"]) < day <= item["until"],
            project=key,
        )
        if accepts and result == "已合作":
            check("重复接受", "邀请", item["status"], project=key)
            item.update(status="在售", acceptedDay=day, until=day + 3)
            expected.extend((member, None, 1, "合作场地费") for member in team)
            notices[key, title + "各出资1币，明日起出售", None] += 1
        elif not accepts and result == "已付4币":
            check("重复成交或未接受", "在售", item["status"], project=key)
            item.update(status="售出", soldDay=day, buyer=actor)
            expected.extend((actor, member, 2, "项目分成") for member in team)
            notices[key, title + "售出，各得2币", actor] += 1
    active = {}
    for key, item in projects.items():
        if item["status"] not in ("在售", "邀请"):
            continue
        if item["until"] <= day:
            notices[key, item["title"] + item["status"] + "到期未成交", None] += 1
            item.update(status=item["status"] + "到期", expiredDay=day)
        else:
            active[key] = {k: item[k] for k in ("team", "title", "status", "until")}
            active[key]["day"] = item.get("acceptedDay", item["day"])
    check("日末项目登记", active, world.get("projects30", {}))
    for e in world["evidence"]:
        if e["kind"] == "socialResult" and "project" in e:
            key = e["project"]
            check(
                "项目通知对象",
                projects.get(key, {}).get("team"),
                e["members"],
                project=key,
            )
            notices[key, e["result"], e.get("buyer")] -= 1
    for event, missing in notices.items():
        check("项目通知差额", 0, missing, event=event)


def cash_entries(world, actions, expected, check):
    votes = {
        a["actor"]
        for a in actions
        if a["action"] == "vote" and a["decision"] in (None, "确认")
    }
    for e in world["evidence"]:
        if e["kind"] == "collective":
            for actor in e["members"]:
                check("社团出资授权", True, actor in votes, actor=actor)
                expected.append((actor, None, 2, "社团共同活动"))
    for attempt in actions:
        if attempt.get("paid"):
            actor, peer = attempt["actor"], attempt["peer"]
            if not world["cfg"].get("balance43"):
                check("当面赠款对象", peer, world["people"][actor]["meet"], actor=actor)
            check("赠款金额", 5, attempt["paid"], actor=actor)
            expected.append((actor, peer, 5, "朋友互助"))
    actual = Counter()
    balances = Counter()
    for index, (payer, peer, amount, label) in enumerate(world["ledger"]):
        if label not in LABELS:
            continue
        actual[payer, peer, amount, label] += 1
        balances[payer, label, -amount] += 1
        if peer is not None:
            balances[peer, label, amount] += 1
        yield {
            "day": world["day"],
            "index": index,
            "payer": payer,
            "peer": peer,
            "amount": amount,
            "label": label,
        }
    wanted = Counter(expected)
    for key in wanted | actual:
        check("交易入账笔数", wanted[key], actual[key], entry=key)
    for p in world["people"]:
        if p["alive"]:
            for label, change in p.get("balance", []):
                if label in LABELS:
                    balances[p["id"], label, change] -= 1
    for key, missing in balances.items():
        check("个人收支笔数差额", 0, missing, entry=key)


def trace(start, days):
    """Follow each registered item through settlement or the last observed day."""
    attempts, ledger, errors = [], [], []
    pledges = [
        new_pledge(x["due"] - 1, x["actor"], x["peer"], x["action"])
        for x in start.get("pledges30", [])
    ]
    projects = {}
    for key, active in start.get("projects30", {}).items():
        projects[key] = {**active, "id": key, "day": int(key.split("-")[0])}
        if active["status"] == "在售":
            projects[key]["acceptedDay"] = active["day"]
    before = start
    count = 0
    for world, log in days:
        count += 1
        day = world["day"]
        check = partial(compare, errors, day)
        check("日期连续", before["day"] + 1, day)
        actions = list(orders(world, log, check))
        attempts.extend(actions)
        for item in actions:
            if item.get("delivered") and item["action"] in PLEDGES:
                pledges.append(
                    new_pledge(day, item["actor"], item["peer"], item["action"])
                )
        expected = []
        settle_pledges(
            before,
            world,
            [x for x in pledges if x["status"] == "未到期"],
            expected,
            check,
        )
        settle_projects(world, projects, actions, expected, check)
        ledger.extend(cash_entries(world, actions, expected, check))
        before = world
    p = Counter(item["status"] for item in pledges)
    j = Counter(item["status"] for item in projects.values())
    summary = {
        "startDay": start["day"],
        "endDay": before["day"],
        "days": count,
        "pledges": {
            "registered": len(pledges),
            "fulfilled": p["履约"],
            "breached": p["违约"],
            "cancelled": p["取消"],
            "pending": p["未到期"],
            "missing": p["缺少结果"],
            "cashPaid": sum(x["cash"] for x in pledges),
            "mealsTransferred": sum(x["meals"] for x in pledges),
        },
        "projects": {
            "invited": len(projects),
            "accepted": sum("acceptedDay" in x for x in projects.values()),
            "sold": j["售出"],
            "expiredInvitation": j["邀请到期"],
            "expiredSale": j["在售到期"],
            "pendingInvitation": j["邀请"],
            "onSale": j["在售"],
        },
        "ledger": {
            label: {
                "count": sum(x["label"] == label for x in ledger),
                "amount": sum(x["amount"] for x in ledger if x["label"] == label),
            }
            for label in LABELS
        },
        "errors": len(errors),
    }
    return {
        "summary": summary,
        "pledges": pledges,
        "projects": list(projects.values()),
        "attempts": attempts,
        "ledger": ledger,
        "errors": errors,
    }
