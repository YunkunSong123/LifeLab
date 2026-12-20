"""Institutional, economic, social and survey refinements for the balance43 study."""

import json
from collections import Counter

from . import economy, industry, shocks

REFORM_DAYS = 60
LEVY_THRESHOLD = 260
LEVY_STEP = 40
LIQUIDITY_THRESHOLD = 300
LIQUIDITY_STEP = 50
HOME_UPKEEP = 1
GUARDIAN_RESERVE = 2
CASH_LOW_DAYS = 4
LOSS_DAYS = 10
ARREARS_LIMIT = 5
BED_DAYS = 30
FADE_DAYS = 90
DAILY_GOODS_IMPULSE = 2
POSTING_RESERVE_BUFFER = 10


def levy(cash, guarantee):
    """Gradual reform levy above housing/equipment savings, capped at guarantee."""
    return min(max(0, cash - LEVY_THRESHOLD) // LEVY_STEP, guarantee)


def liquidity_levy(cash):
    """Standing closed-economy liquidity stabilizer on idle cash above 300 coins."""
    return max(0, cash - LIQUIDITY_THRESHOLD) // LIQUIDITY_STEP


def income_tax(income, *, reform=False):
    """Round the entire marginal schedule once so take-home pay never falls."""
    numerator = 3 * (max(0, income - 10) + max(0, income - 30))
    if reform:
        numerator += 4 * (max(0, income - 15) + max(0, income - 35))
    return numerator // 20


def unspent_subsidy(world):
    """Boom green-energy appropriation still earmarked for energy procurement."""
    return max(
        0,
        world.get("subsidy", 0)
        - world.get("filledOrders", 0) * industry.PRICES["能源"],
    )


def posting_reserve(world):
    """Minimum working cash retained when quoting job openings."""
    return max(16, world["price"] + POSTING_RESERVE_BUFFER)


def food_tight(world):
    """Only inject a farm option into work menus when food supply is actually tight."""
    if world["day"] <= 1 or world["price"] > 6 or world.get("rationed"):
        return True
    market = world.get("market") or world.get("previousFood43")
    if not market:
        return True
    return 100 * market["supply"] < max(1, market["demand"]) * 115


def reform_notice(world):
    guarantee = max(world["cfg"].get("guarantee", 0), 8)
    seats = world["cfg"].get("seats", 4) + 8
    return (
        f"本轮改革持续{REFORM_DAYS}天。每日晨起补助后、返还前，"
        f"成年人现金超过{LEVY_THRESHOLD}币的部分每满{LEVY_STEP}币征1币，每天最多{guarantee}币。"
        f"财政量力向成年人发基本保障，每人每天至多{guarantee}币。"
        "日末工资加经营利润超过15币和35币的部分各加征20%，两档叠加，与常态所得税合计后向下取整。"
        f"转岗培训每天{seats}席。晚市技能课本人免费，须主动选，需外部供给和公共经费。"
    )


def announcements(world, events):
    if "教育与再分配改革" in events:
        events["教育与再分配改革"]["规则"] = reform_notice(world)
    if "信贷紧缩" in events:
        events["信贷紧缩"]["规则"] = (
            "冻结设备赊购。每日还款最高18币，保留至少12币或基础粮价加5币，取较高者。"
            f"缓还不免本金，连续{ARREARS_LIMIT}期拖欠才触发清算。"
        )


def explain(world, person, slot, obs):
    obs["规则修订43"] = True
    if world["cfg"].get("choice44"):
        obs["编号选择44"] = True
    fields = obs["可选顶层字段及合法值"]
    if slot == "market":
        if "外卖" in fields.get("extra", ()):
            from . import markets42

            if not markets42.can_cook(world, person):
                obs["外卖须补食材"] = True
                obs["说明"] += "餐柜没有可用于外卖的余餐，选择外卖时须同时选择购买或领取食材。"
        effects = obs.get("服务效果")
        if isinstance(effects, dict):
            if "日用品" in effects:
                effects["日用品"] = (
                    f"心情刺激+{DAILY_GOODS_IMPULSE}，有健康负担时另减轻1点"
                )
            if "床垫" in effects:
                effects["床垫"] = f"{BED_DAYS}天睡眠每小时多恢复1点精力"
    elif slot == "work":
        if "housing" in fields:
            obs["购房条件"] = (
                f"选择购房将立即全款支付{world['house_price']}币购入自住房（需保留60币），"
                f"从今日起免交房租（平时每天3币、住房危机核心区10币），仅按日缴{HOME_UPKEEP}币自住房维护费且免受外围迁居。"
                "先于设备投资和发布岗位结算，省略则暂不购房。"
            )
        obs["常态税费"] = (
            "日末工资加经营利润10币以内免税，超出10币部分征15%，超出30币部分再加征15%。含改革附加税合计后向下取整。"
            f"晨起现金超过{LIQUIDITY_THRESHOLD}币的部分每满{LIQUIDITY_STEP}币征1币用于维持全镇财政流动。"
        )
        obs["毛利口径"] = (
            "“一批按标价全售毛利”假设全部售出；实际收入请结合“按历史成交率估算每批毛利”"
            "和昨日市场供需判断。自用不计销售，无供应日不更新成交率。"
        )


def check_day(world, rows, log, counts, errors):
    from . import social30

    expected_gifts = Counter()
    expected_leads = Counter()
    social_actors = set()
    for key, event in rows.items():
        slot = event["slot"]
        actor = event["actor"]
        receipt = log[key]["receipt"]
        if slot == "market":
            obs = json.loads(log[key]["messages"][1]["content"])
            if (
                "外卖" in obs["可选顶层字段及合法值"].get("extra", ())
                and not obs["开市供给"]
                and not obs["今晚用餐"]["家中可吃餐数"]
            ):
                errors["无食材仍展示外卖"] += 1
        if slot == "social":
            social_actors.add(actor)
            pick = event["pick"]
            if pick.startswith(("give", "refer")) or pick == "jobLead":
                checks = (log[key].get("confirmation33") or {}).get("checks", [])
                if event.get("source") != "rule" and [
                    (item["field"], item["decision"]) for item in checks
                ] != [("social", "确认")]:
                    errors["赠款或引荐没有本人确认"] += 1
            if "vote" in event["menu"]:
                club = world.get("clubs", {}).get(world["people"][actor].get("club"))
                if club and len(club["members"]) < 2 and pick == "vote":
                    counts["单人社团投票"] += 1
            if pick.startswith("give") and not event.get("withdrawn"):
                peer = event["peers"][int(pick[4:])][0]
                if receipt.get("对象") != social30.label(world["people"][peer]):
                    errors["直接赠款回执对象错误"] += 1
                spent = receipt.get("赠送支出", 0)
                if spent == 5:
                    expected_gifts[actor, peer, 5, "朋友互助"] += 1
                    counts["直接赠5币"] += 1
                elif spent != 0:
                    errors["直接赠款回执金额异常"] += 1
            if (pick.startswith("refer") or pick == "jobLead") and not event.get("withdrawn"):
                if pick == "jobLead":
                    peer = int(event["extras"]["to"].rsplit("#", 1)[1])
                else:
                    peer = event["peers"][int(pick[5:])][0]
                recipient = world["people"][peer]
                if receipt.get("对象") != social30.label(recipient):
                    errors["引荐回执对象错误"] += 1
                if recipient["alive"] and not recipient.get("away"):
                    expected_leads[actor, peer] += 1
                    if receipt.get("已引荐") is not True:
                        errors["缺少工作引荐回执"] += 1
                    counts["工作引荐"] += 1
    recorded = Counter(
        (e["actor"], e["peer"]) for e in world["evidence"] if e["kind"] == "referral43"
    )
    active = Counter(
        (a, p["id"]) for p in world["people"] for a in p.get("leads43", ())
    )
    if expected_leads != recorded or recorded != active:
        errors["工作引荐与授权或生效名单不符"] += 1
    actual_gifts = Counter(
        tuple(entry)
        for entry in world["ledger"]
        if entry[3] == "朋友互助" and entry[0] in social_actors
    )
    if expected_gifts != actual_gifts:
        errors["直接赠款账目与授权回执不符"] += 1
    for event in world["evidence"]:
        if event["kind"] != "invite39":
            continue
        op = event["event"]
        a, b = event["actor"], event["peer"]
        p, q = world["people"][a], world["people"][b]
        if op == "together":
            counts["邀约同住达成"] += 1
            if not (
                p["partner"] == b
                and q["partner"] == a
                and p.get("together")
                and q.get("together")
            ):
                errors["邀约同住结果与伴侣状态不符"] += 1
        elif op == "expecting":
            counts["邀约育儿达成"] += 1
            if not (
                p["partner"] == b
                and q["partner"] == a
                and p.get("expect")
                and p.get("expect") == q.get("expect")
            ):
                errors["邀约育儿结果与预计育儿状态不符"] += 1
    balances = {p["id"]: p["start"] for p in world["people"]}
    for payer, recipient, amount, label in world["ledger"]:
        if payer is not None:
            balances[payer] -= amount
            if label == "抚养" and balances[payer] < GUARDIAN_RESERVE:
                errors["抚养支出动用监护人开工底金"] += 1
        if recipient is not None:
            balances[recipient] += amount
    for p in world["people"]:
        if p["alive"] and p.get("cashLow43", 0) < 0:
            errors["作坊低现计数异常"] += 1
