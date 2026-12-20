"""Private, read-only settlement summaries for the next decision of the same kind."""

from . import engine


def expense(person, reason):
    return sum(
        -amount for label, amount in person["balance"] if label == reason and amount < 0
    )


def work(person, choice):
    pick = choice["pick"]
    if pick == "seek":
        intent = "求职"
        if person["worker"] is not None:
            status = "受雇"
        elif person["declined"]:
            status = "按净报酬比较后未接单"
        else:
            status = "未匹配到岗位"
    elif pick == "crew":
        intent = "尝试购设备和招人"
        status = (
            "已招人"
            if person["staff"]
            else "未招到人"
            if person["posted"]
            else "未发布岗位"
        )
    elif pick == "pass":
        intent = "不参与"
        status = "未报名"
    else:
        intent = "自营" + engine.JOBS[int(pick[3:])]
        status = "已开工" if person["minutes"].get("工作") else "未开工"
    data = {
        "意向": intent,
        "结果": status,
        "实际安排": person["job"],
        "工作分钟": person["minutes"].get("工作", 0),
        "工资收入": person["paid"],
        "当日经营损益": person["profit"],
    }
    if pick == "crew":
        data.update(
            已有设备=bool(person["tool"]),
            雇员人数=len(person["staff"]),
            工资支出=expense(person, "劳动工资"),
        )
    return data


def market(person, choice):
    requested, _, price = person["foodRequest"]
    paid = expense(person, "商品交易")
    bought, remainder = divmod(paid, price)
    relief = int(bool(person.get("recovered_pack")))
    received = person["food"] - relief
    own = received - bought
    if remainder or own < 0 or received > requested:
        raise ValueError("食材回执与结算不一致")
    data = {
        "意向": "不参与"
        if choice["pick"] == "pass"
        else "申请食材"
        if requested
        else "不补食材",
        "申请份数": requested,
        "购入": bought,
        "自用库存": own,
        "救济": relief,
        "订单缺口": requested - received,
        "食材支出": paid,
    }
    item = choice["extras"].get("extra")
    if person.get("foodCredit42"):
        grant = sum(
            amount for label, amount in person["balance"] if label == "晚市首份补差"
        )
        data["食材财政补差"] = grant
        data["食材个人净支出"] = paid - grant
    if item:
        result = person.get("pendingServiceReceipt")
        if not result:
            raise ValueError("加购缺少结算回执")
        data.update(加购=item, 加购结果=result, 服务支出=expense(person, item))
    if "shift" in choice["extras"]:
        data.update(
            申请班次=choice["extras"]["shift"], 夜班已安排=person["tomorrow_night"]
        )
    return data


SOCIAL = {
    "friend": "交友",
    "meet": "见面",
    "date": "约会",
    "home": "同住",
    "child": "共同育儿",
    "give": "赠送5币",
    "refer": "引荐",
    "end": "结束友谊",
    "split": "解除伴侣关系",
}


def social(world, person, choice):
    pick = choice["pick"]
    if "directReceipt" in choice:
        return choice["directReceipt"]
    if choice.get("withdrawn") and world["cfg"].get("social30"):
        return {"结果": "已撤回"}
    if pick == "pass":
        return {"意向": "不参与", "结果": "未发起"}
    if pick == "vote":
        cost = expense(person, "社团共同活动")
        return {
            "意向": "支持社团活动",
            "结果": "出资" if cost else "未出资",
            "支出": cost,
        }
    if pick == "leave":
        return {"意向": "退出社团", "结果": "已退出"}
    if pick.startswith(("join", "found")):
        club = world["clubs"][person["club"]]
        return {
            "意向": "加入社团" if pick.startswith("join") else "发起社团",
            "结果": club["name"],
        }
    # Only the selected person's public name may leave the opportunity set.
    action = pick.rstrip("0123456789")
    peer = choice["peers"][int(pick[len(action) :])][0]
    data = {"意向": SOCIAL[action], "对象": world["people"][peer]["name"]}
    if choice.get("withdrawn"):
        data["结果"] = "已撤回"
    elif action in ("end", "split"):
        data["结果"] = "已结束"
    elif person["meet"] != peer:
        data["结果"] = "未见面"
    elif world["cfg"].get("invite39") and not any(
        event["kind"] == "meeting"
        and (
            (event["actor"] == person["id"] and event["actions"][0] == action)
            or (event["peer"] == person["id"] and event["actions"][1] == action)
        )
        for event in world["evidence"]
    ):
        data["结果"] = "主动行动未配对"
    else:
        data.update(结果="已见面", 活动=person["activity"])
        if action == "friend":
            data["已成为朋友"] = bool(person["links"][str(peer)]["friend"])
        elif action == "date":
            data["已结伴"] = person["partner"] == peer
            data["累计约会"] = person["dates"].get(str(peer), 0)
            data["本次已约会"] = any(
                row["kind"] == "meeting"
                and row["actions"] == ["date", "date"]
                and person["id"] in (row["actor"], row["peer"])
                for row in world["evidence"]
            )
        elif action == "home":
            data["已同住"] = bool(person["together"])
        elif action == "child":
            data["已约定育儿"] = bool(person["expect"])
        elif action == "give":
            data["赠送支出"] = expense(person, "朋友互助")
        elif action == "refer":
            data["已引荐"] = True
    return data


def close_day(world, session):
    """Publish only after all transfers, matches, and conservation checks."""
    day = world["day"]
    for choice in world["evidence"]:
        if choice["kind"] != "choice" or choice["source"] == "rule":
            continue
        actor, slot = choice["actor"], choice["slot"]
        person = world["people"][actor]
        record = session.log[f"{world['seed']}/{day}/{actor}/{slot}"]
        if choice["source"] == "fallback":
            detail = {"结果": "系统回退"}
        elif slot == "market":
            detail = market(person, choice)
            person.pop("pendingServiceReceipt", None)
        elif slot == "work":
            detail = work(person, choice)
        else:
            detail = social(world, person, choice)
            if "通信" in choice:
                detail["通信"] = choice["通信"]
        if world["cfg"].get("social30"):
            from . import feedback30

            feedback30.supplement(world, person, choice, detail)
        receipt = {"日": day, **detail}
        if session.replaying and record.get("receipt") != receipt:
            raise ValueError("回放结算与原回执不一致")
        record["receipt"] = receipt
        if choice["source"] == "valid":
            person.setdefault("lastSettlement", {})[slot] = receipt.copy()
    for person in world["people"][: len(session.routes)]:
        if person["alive"]:
            person["dailyRest"] = {
                "日": day,
                "睡眠分钟": person["minutes"].get("睡眠", 0),
                "缺餐数": person["missed_meals"],
            }
            if world["cfg"].get("balance42"):
                rest = person["dailyRest"]
                rest["用餐时无余粮的尝试次数"] = rest.pop("缺餐数")
                rest["实吃餐数"] = person["meals"]
                rest["距每日两餐还差"] = max(0, 2 - person["meals"])
            if person["missed"]:
                person["dailyRest"]["时段冲突"] = [
                    f"{t // 60:02d}:{t % 60:02d} {slot}时在{activity}"
                    for t, slot, activity in person["missed"]
                ]
