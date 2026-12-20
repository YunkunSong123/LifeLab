"""Public current constraints for 0.29. Historical 0.28 decisions stay immutable."""

import json

from . import launch27, launch28, policy, relief29, shocks, survival26

SETTINGS = {**launch27.SETTINGS, "crisis29": True, "weighted29": True}


PROTECTIONS = {
    "限电检修": "农业和医疗产出系数降至85%，其余降至65%。",
    "住房危机": "核心区基础租金3币，保留基础粮价加2币后才收附加租金，上限合计10币。暂停追缴旧欠租。",
    "信贷紧缩": "冻结设备赊购。每日还款最高18币，保留至少12币或基础粮价加5币，取较高者。缓还不免本金。",
    "劳动力外流": "新增外出不超过18至59岁本地非退休人口的20%，病休、待发病及昨日承担照护者不外派。高龄退休另计。",
    "社区疫情": "染疫病休成人可获财政补助，最高一份基础粮价，受可用余额限制。",
}


def active_events(world):
    day = world["day"]
    result = {}
    for key, period in world.get("regimes", {}).items():
        end = period["end"]
        if period["start"] <= day and (not end or day <= end):
            result[period["name"]] = {
                "规则": shocks.REGIMES[key][2],
                "含今日剩余天数": end - day + 1 if end else "长期",
            }
    event = world.get("shock")
    if event and event["start"] <= day <= event["end"] and event["name"] not in result:
        result[event["name"]] = {
            "规则": event["description"],
            "含今日剩余天数": event["end"] - day + 1,
        }
    if world.get("cfg", {}).get("crisis29"):
        if (
            world.get("majorEnds", {}).get("社区疫情") == day
            and "社区疫情" not in result
        ):
            result["社区疫情"] = {
                "规则": "仍有病例或接触者。",
                "含今日剩余天数": "随病例更新",
            }
        for name in result.keys() & PROTECTIONS.keys():
            if name in ("信贷紧缩", "限电检修"):
                result[name]["规则"] = PROTECTIONS[name]
            else:
                result[name]["规则"] += PROTECTIONS[name]
    if world.get("cfg", {}).get("balance42"):
        from . import policy42

        policy42.announcements(world, result)
    if world.get("cfg", {}).get("balance43"):
        from . import policy43

        policy43.announcements(world, result)
    return result


def bulletin(world):
    events = active_events(world)
    if "原料断供" in events:
        events["原料断供"].update(
            {
                "今日全镇原料": world["materials"],
                "分配": "开工经营户均分，同一雇主与雇员共用。每份食材和每件服务各耗一单位，缺料减产，夜班暂停。",
            }
        )
        if world["cfg"].get("social30"):
            events["原料断供"]["配给基数"] = (
                "按本地在世人口计算应急库存和到货，含儿童。原料只分给实际开工的经营户。"
            )
        if world["cfg"].get("crisis29") and world["cfg"].get("weighted29", True):
            events["原料断供"]["分配"] = (
                f"开工经营户按权重分配，农业{world.get('rawWeight', world['price'])}，其他6。"
                "雇员共用雇主配额。每份食材或每件服务耗一单位，夜班暂停。"
            )
        if world["cfg"].get("balance42"):
            events["原料断供"]["其中昨日结转"] = world.get("rawCarry42", 0)
            events["原料断供"]["分配"] += (
                "连续配给时未用新料可结转一晚，次晨重按权重分配，先用旧料。"
            )
    return events


class Session(launch28.StrictSession):
    def present(self, w, p, t, slot, choices, facts):
        view = super().present(w, p, t, slot, choices, facts)
        if (
            slot == "social"
            and w["cfg"].get("crisis29")
            and not w["cfg"].get("social30")
        ):
            from . import letters29

            letters29.apply(view, f"{w['seed']}/{w['day']}/{p['id']}/social")
        obs = json.loads(view.messages[1]["content"])
        if slot == "social" and w["cfg"].get("social30"):
            from . import social30

            social30.present(view, w, p, obs)
        events = bulletin(w)
        obs["当前事件"] = "、".join(events) or "平常"
        if events:
            obs["生效中规则"] = events
            if "近期变化" in obs:
                obs["近期变化"] = obs["当前事件"]
        if slot in ("work", "market"):
            deficit = p.get("mealDeficit", 0)
            fast = p.get("fastDays", 0)
            if w["cfg"].get("crisis29"):
                obs["生存"] = (
                    f"截至昨日连续零餐{fast}天，欠{deficit}餐，每天加2减实吃。欠30餐进入{relief29.CARE_DAYS}天病休救治。"
                    f"连续未睡{p.get('awakeDays', 0)}天，重度睡债{p.get('severeDebt', 0)}分钟，每日加360减实睡。"
                    f"连续零餐14天、连续未睡3天或重度睡债1440分钟均次晨死亡，救治期也适用。"
                    f"缺餐或缺觉降低工作、学习和恢复效率，今日系数{p.get('capacity26', 1):.0%}。一份食材供3餐。"
                )
                if relief29.needs_food(p) or "careDeadline" in p:
                    obs["饥饿风险"] = {
                        "今天已吃": p["meals"],
                        "救治剩余天数含今日": p["careDeadline"] - w["day"] + 1
                        if "careDeadline" in p
                        else "未进入",
                        "连续达标天数": p.get("careStreak", 0),
                        "恢复": "救治期吃至少2餐且睡满420分钟额外减欠1，接受诊疗再减1。连续达标两天且欠餐低于30即可恢复，期满未恢复次晨死亡。晚市可能获援，不保证有粮。",
                    }
                if slot == "market" and "aid" in facts.get("附加选项", {}):
                    price = facts.get("食材单价", w["price"])
                    obs["自愿援助"] = (
                        f"aid可省略。晚餐前自留3餐，最多赠亲友或按每餐{(price + 2) // 3}币向公共机构出售3餐，按需成交。"
                    )
                if p.get("aidReceipt") and p["aidReceipt"]["日"] == w["day"] - 1:
                    obs["昨日援助"] = p["aidReceipt"]
            elif deficit >= 20 or fast >= 7:
                obs["饥饿风险"] = {
                    "累计欠餐距死亡线": survival26.MEAL_DEFICIT - deficit,
                    "连续零餐距死亡线天数": survival26.FAST_DAYS - fast,
                    "今天已吃": p["meals"],
                    "规则": "任一达线即次晨死亡。吃一餐只能中断零餐连续天数，全天两餐欠餐不变，三餐减一。",
                }
        if slot == "market" and w.get("rationed"):
            obs["本人今日因原料不足减产"] = p.get("rawLost", 0)
        if w["cfg"].get("social30"):
            from . import feedback30

            feedback30.explain(view, w, p, slot, obs)
        view.messages[1]["content"] = policy.encode(obs)
        return view
