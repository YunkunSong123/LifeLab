"""Rules shown to decision makers in the next, opt-in study."""

import random

from . import industry, shocks


def free_course(world, person):
    return bool(
        world["cfg"].get("balance42")
        and shocks.active(world, "reform")
        and person.get("age", 0) >= 18
        and person.get("alive", True)
        and not person.get("away")
        and not person.get("sick")
    )


def service_price(world, person, item):
    if item == "技能课" and free_course(world, person):
        return 0
    return industry.PRICES[industry.GOODS[item]]


def levy(cash, guarantee):
    return min(max(0, cash - 100) // 5, guarantee * 2)


def reform_notice(world):
    guarantee = max(world["cfg"].get("guarantee", 0), 8)
    seats = world["cfg"].get("seats", 4) + 8
    return (
        f"每日晨起补助后、返还前，成年人现金超过100币的部分每满5币征1币，每天最多{2 * guarantee}币。"
        f"财政量力向成年人发基本保障，每人每天至多{guarantee}币。"
        "日末工资加经营利润超过15币和35币的部分分别每满5币加征1币，两档叠加。"
        f"转岗培训每天{seats}席。晚市技能课本人免费，须主动选，需外部供给和公共经费。"
    )


def technology(world):
    if world.get("retired"):
        return "柜台、配送与部分零售岗位已经退出，后续升级不会再次淘汰岗位。"
    if world.get("diffusion_day"):
        return "已达到扩散门槛，旧岗位将在次日退出。"
    return "达到扩散门槛后，柜台、配送与部分零售岗位将一次性退出。"


def supply_draws(world, person):
    # Same uniforms under each scenario. A draw changes only the offered quantity,
    # never the chosen quantity or the availability of the first three meals.
    rng = random.Random(f"extras42/{world['seed']}/{world['day']}/{person['id']}")
    change = round(100 * shocks.effect(world, "demand", 0))
    return [rng.randrange(100) < threshold + change for threshold in (68, 38)]


def food_limit(world, person, affordable):
    if affordable <= 1 or not world["cfg"].get("balance42"):
        return affordable
    return min(affordable, 1 + sum(supply_draws(world, person)))


def quantity_notice(world):
    change = round(100 * shocks.effect(world, "demand", 0))
    return (
        f"首份食材不受影响。两次额外备货名额独立开放，概率分别为{68 + change}%和{38 + change}%。"
        "按可用余额和餐柜余量列出能选的份数，自主决定是否购买。"
    )


def announcements(world, events):
    if "教育与再分配改革" in events:
        events["教育与再分配改革"]["规则"] = reform_notice(world)
    if "技术扩散" in events:
        events["技术扩散"]["规则"] = "作坊可投资升级。" + technology(world)
    for name in ("消费低迷", "消费旺季"):
        if name in events:
            events[name]["规则"] = quantity_notice(world)
    if "文化周" in events:
        events["文化周"]["规则"] = "双人活动仍免费，实际见面双方各额外获得2点心情刺激。"


def explain(world, person, slot, obs):
    from . import leisure42

    fields = obs["可选顶层字段及合法值"]
    if "leisure" in fields:
        obs["个人活动效果"] = leisure42.describe()
        obs["当前精神负荷"] = person["drive"]
        last, title, streak = person.get("repeat42", (None, None, 0))
        if last == world["day"] - 1:
            obs["截至昨日连续活动"] = {"活动": title, "天数": streak}
    if "转岗进度" in obs:
        obs["转岗进度"] = obs["转岗进度"].replace("另购技能课", "晚市技能课")
    if slot == "market":
        obs["备货规则"] = quantity_notice(world)
        if world.get("rationed"):
            obs["配给期晚市"] = (
                "自取后先分首份。未进餐且空柜者优先，其次其他空柜者，再到尚有余餐者。同档抽签，仍可能缺货。"
            )
    if slot == "social":
        obs["双人活动效果"] = leisure42.describe_pair()
    if slot != "work":
        return
    obs["晚市时间"] = (
        "19:30仅开放一次，工作或通勤未结束无法下单。预计数按常规工时含必要减班计算，"
        "延长班次会压缩通勤余量，可能错过晚市。空餐柜可能整天无饭。"
    )
    obs["工时口径"] = (
        "基础班次以18点社交为参照，含午休、不含通勤。自营不会因钱少自动加班。"
        "精力低于35或睡债至少600分钟时缩短2小时，最短1小时。"
    )
    if person.get("careShift42"):
        obs["工时口径"] = (
            "照护结束后再出发，最长4小时。精力低于35或睡债至少600分钟再缩短2小时，最短1小时。"
        )
    if "hours" in fields:
        obs["自营工时"] = (
            "仅直接报名职业可填hours，省略为常规，缩短与必要减班不叠加。"
            f"精力大于45且无必要减班才可延长，最多{min(world['cfg']['work_limit'], 10 - person['care'])}小时。"
        )
    obs["毛利口径"] = "估算现金销售减生产成本，自用不计销售。无供应日不更新成交率。"
    for row in obs["选项"]:
        if "按当前余额预计自营小时" in row:
            row["预计常规自营小时"] = row.pop("按当前余额预计自营小时")


def check_day(world, rows, log, counts, errors):
    free = set()
    for key, event in rows.items():
        slot = event["slot"]
        person = world["people"][event["actor"]]
        receipt = log[key]["receipt"]
        if slot == "work" and event["pick"].startswith("job"):
            from . import engine

            choice = event["extras"].get("hours", "常规")
            job = int(event["pick"][3:])
            limit = min(world["cfg"]["work_limit"], 10 - person["care"])
            if person.get("careShift42"):
                limit = min(4, limit)
            base = min(limit, engine.HOURS[job // 3])
            if (
                person.get("hours42") != choice
                or receipt.get("自营工时选择") != choice
                or person["hours"] > limit
                or (person["hours"] > base and choice != "延长2小时")
                or (choice == "缩短2小时" and person["hours"] != max(1, base - 2))
            ):
                errors["自营工时与本人选择或上限不符"] += 1
            counts["工时选择/" + choice] += 1
        if slot != "market":
            continue
        if receipt["申请份数"] > food_limit(world, person, 3):
            errors["订单超过本人备货上限"] += 1
        if person.get("foodCredit42"):
            expected_credit = person["foodCredit42"] if receipt["购入"] else 0
            if (
                receipt.get("食材财政补差") != expected_credit
                or receipt.get("食材个人净支出")
                != receipt["食材支出"] - expected_credit
            ):
                errors["晚市补差与实付不符"] += 1
        selected = event["extras"].get("extra")
        if selected != "技能课":
            continue
        expected = service_price(world, person, selected)
        success = receipt.get("加购结果") == "成交"
        duration = sum(
            b - a for a, b, title, _, _ in person["plan"] if title == "技能课"
        )
        if duration != 60 * success or receipt["服务支出"] != expected * success:
            errors["技能课成交与实际时段或收费不符"] += 1
        if expected == 0 and success:
            free.add(person["id"])
            if (
                person.get("freeCourse42") != world["day"]
                or receipt.get("公共代付") != industry.PRICES["教育"]
            ):
                errors["免费技能课回执不符"] += 1
    payouts = [
        amt for a, b, amt, why in world["ledger"] if a is None and why == "免费技能课"
    ]
    marked = {p["id"] for p in world["people"] if p.get("freeCourse42") == world["day"]}
    if marked != free or payouts != [industry.PRICES["教育"]] * len(free):
        errors["免费技能课人数或财政结算不符"] += 1
    if free:
        counts["免费技能课完成"] += len(free)
