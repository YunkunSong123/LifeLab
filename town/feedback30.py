"""Show material consequences before action, then reconcile with the closed ledger."""

from . import economy, engine, industry


def explain(view, w, p, slot, obs):
    obs["本人"] = f"{p['name']}#{p['id']}"
    fields = obs["可选顶层字段及合法值"]
    if w["cfg"].get("daily40") and p.get("displaced") and not p.get("returned"):
        obs["转岗进度"] = (
            f"已培训{p['training']}/3次，结业次日起可按常规条件求职或自营。"
            "培训免费，另购技能课不抵转岗培训。"
        )
    if slot == "market":
        obs["今晚用餐"] = {
            "今天已吃": p["meals"],
            "家中可吃餐数": p["pantry"],
            "不补食材且无受援时晚餐可吃": bool(p["pantry"]),
            "不补食材且无受援时今晚连续零餐天数": 0
            if p["meals"] or p["pantry"]
            else p.get("fastDays", 0) + 1,
            "说明": "库存是待售原料，不能直接吃。需选择领取或购买，晚市后才入餐柜。加购服务不能替代食材。",
        }
        for option in obs["选项"]:
            key = view.mapping[option["编号"]]
            if key in ("pass", "0"):
                option["行动"] += "，不领取食材"
                if not p["pantry"]:
                    option["行动"] += "，无其他援助将吃不到晚餐"
        if "shift" in fields:
            obs["排班条件"] = (
                "夜班为次日意向，晚间复核体力、睡债、工作和资金，次晨仍受病休和灾害限制。"
            )
        if "budget" in fields:
            obs["家庭安排"] = (
                "care为照护偏好，budget为育儿支出偏好，同住双方均选共同才共担。持续到变更。"
            )
    elif slot == "work":
        if "asset" in fields:
            obs["作坊报价"] = w["firmOffers35"][p["id"]]
            obs["作坊选择"] = (
                "asset仅在愿意时填写，需单独确认，购房先结算，报价只对今天有效。可单独决定，省略不交易。"
            )
        obs["晚市时间"] = (
            "19:30仅开放一次，仍在通勤或工作不能下单。按当前余额、精力和睡债预估自营工时，交易改变余额可能改班。往返通勤超出可用时间就会错过晚市，空餐柜可能整天没饭吃。"
        )
        obs["自营结算"] = (
            "明确选职业即报名开工，滞销风险自负。求职或招工未成时可能自行生产，预计不盈利则暂缓。"
        )
        if "housing" in fields:
            obs["购房条件"] = (
                "选择购房将立即全款买房，先于设备投资和发布岗位。需保留60币，省略不买。"
            )
        if "pool" in fields:
            obs["合作条件"] = (
                "只在无设备自营开工时配对，平分销售扣投入的差额，付款受现金限制。"
            )
        departure = obs["分钟"]
        after_care = w["cfg"].get("balance42") and p.get("careShift42")
        if after_care:
            end = p["careShift42"]
            departure = end + (0 if p["breakfast"] else 30)
            obs["照护后短班"] = (
                f"照护到{end // 60:02d}:{end % 60:02d}，"
                + ("" if p["breakfast"] else "先留30分钟吃早餐，")
                + f"{departure // 60:02d}:{departure % 60:02d}出发。"
                "可选一项自营职业或不参与，最长4小时，不占用照护时间。"
            )
            obs["自营结算"] = "选择职业即预约班次，照常支付生产成本，自担滞销风险。"
        for option in obs["选项"]:
            pick = view.mapping[option["编号"]]
            if pick.startswith("job"):
                job = int(pick[3:])
                hours = min(
                    w["cfg"]["work_limit"], engine.HOURS[job // 3], 10 - p["care"]
                )
                hours = engine.self_employed_hours(w["cfg"], p, hours)
                if after_care or w["cfg"].get("balance43"):
                    from .cognition17 import time_preview

                    duration = 60 * hours + (
                        0 if after_care else 30 * (hours >= 5)
                    )
                    option["预览"]["基础班次不含通勤"] = time_preview(
                        departure, duration, 1080
                    )
                option["按当前余额预计自营小时"] = hours
                option["赶上晚市可用往返通勤分钟"] = (
                    1170 - departure - hours * 60 - 30 * (hours >= 5)
                )
                candidate = {**p, "work": job}
                option["按历史成交率估算每批毛利"] = round(
                    economy.revenue_margin(w, candidate), 2
                )
    if w["cfg"].get("balance42"):
        from . import policy42

        policy42.explain(w, p, slot, obs)
        if slot == "work" and p.get("careShift42"):
            obs["晚市时间"] = (
                "19:30仅开放一次，工作或通勤未结束无法下单。可用通勤时间已扣除照护及出发前的用餐时间。"
            )
    if w["cfg"].get("balance43"):
        from . import policy43

        policy43.explain(w, p, slot, obs)


def supplement(w, p, choice, detail):
    if w["cfg"].get("daily40"):
        plan = p.get("leisure40")
        if plan and plan["slot"] == choice["slot"]:
            detail["个人休闲"] = {
                "指定": plan["choice"] or ("不指定" if plan["declined"] else "未填写"),
                "实际分钟": plan["minutes"],
            }
            if "effects" in plan:
                detail["个人活动效果"] = plan["effects"]
        if choice["slot"] == "market" and choice["extras"].get("extra") == "演出":
            detail["观看分钟"] = sum(
                b - a for a, b, title, _, _ in p["plan"] if title == "演出"
            )
    if w["cfg"].get("invite39") and choice["slot"] == "social":
        from . import invite39

        invite39.supplement(w, p, choice, detail)
        if p.get("outing42"):
            detail["双人活动效果"] = p["outing42"]
    if "技术未执行" in choice:
        detail["技术未执行"] = choice["技术未执行"]
        if "crew" in choice["技术未执行"]:
            detail.update(意向="招聘", 结果="技术原因未执行")
        if "action" in choice["技术未执行"] or "target" in choice["技术未执行"]:
            detail.update(意向="社交未完成", 结果="技术原因未执行")
    if "交易复核" in choice:
        checks = choice["交易复核"]
        detail["交易复核"] = checks
        if choice["slot"] == "social" and checks[0]["决定"] != "确认":
            decision = checks[0]["决定"]
            detail.update(
                意向=checks[0]["行动"],
                结果="已撤回" if decision == "撤回" else decision,
            )
    a = choice["extras"]
    pick = choice["pick"]
    if choice["slot"] == "work":
        if w["cfg"].get("balance42") and p.get("careShift42"):
            detail["照护结束分钟"] = p["careShift42"]
            detail["照护后自营分钟"] = detail["工作分钟"]
        if "hours42" in p:
            detail["自营工时选择"] = p["hours42"]
        elif "hours" in a:
            detail["自营工时选择"] = "未直接报名自营，工时选项不适用"
        if "asset" in a:
            detail["作坊交易"] = choice["assetResult"]
            detail["作坊交易净收支"] = sum(
                amount
                for label, amount in p["balance"]
                if label in ("作坊收购", "清偿设备款", "自动化升级")
            )
        if "pool" in a:
            detail["合作"] = (
                "独立"
                if a["pool"] == "独立"
                else "未配成（需无设备自营开工且有人配对）"
                if p["coop"] is None
                else "已配对"
            )
            detail["合作净收支"] = p["co_net"]
        if "housing" in a:
            detail["本次购房支出"] = -sum(
                x for label, x in p["balance"] if label == "购入自住房"
            )
        if pick in ("seek", "crew") and not p["staff"] and p["worker"] is None:
            detail["后续安排"] = "转自营" if detail["工作分钟"] else "未开工"
        if pick.startswith("job") and not detail["工作分钟"]:
            raise ValueError("明确自营意向没有排班")
    elif choice["slot"] == "market":
        detail["全日实吃餐数"] = p["meals"]
        detail["日末可吃餐数"] = p["saved_food"]
        if "aid" in a:
            aid = p.get("aidReceipt", {})
            provided = aid.get("提供", 0) if aid.get("日") == w["day"] else 0
            detail["援助申请"] = a["aid"]
            detail["实际提供餐数"] = provided
            if not provided:
                detail["未成交说明"] = (
                    "自留3餐后须有余餐，且须有符合条件的对象，公共收购另需财政余额"
                )
        if "shift" in a and a["shift"] == "夜班" and not p["tomorrow_night"]:
            detail["未排夜班"] = "未通过晚间复核或没有复核时段"
        if "extra" in a:
            from . import policy42

            price = policy42.service_price(w, p, a["extra"])
            if not price and detail["加购结果"] == "成交":
                detail["公共代付"] = industry.PRICES["教育"]
            if detail["服务支出"] != (price if detail["加购结果"] == "成交" else 0):
                raise ValueError("服务回执金额不符")
    elif pick == "mail" and w["cfg"].get("simple38"):
        from . import social30

        names = social30.recipients(a)
        if (
            not names
            or names != detail.get("收件人")
            or names[0] != detail.get("对象")
            or not detail.get("表达")
            or detail.get("通信") != "已送达"
        ):
            raise ValueError("日常互动回执与收件人或投递状态不符")
    elif "活动" in detail:
        event = next(
            e
            for e in w["evidence"]
            if e["kind"] == "meeting" and p["id"] in (e["actor"], e["peer"])
        )
        detail["活动依据"] = event["origin"]
    elif pick == "vote" and not detail.get("支出"):
        detail["未出资说明"] = "需至少两位有支付能力的成员支持且过半"
