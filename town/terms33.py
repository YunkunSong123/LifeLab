"""Describe non-social commitments from the resident's visible menu only."""


def equipment(obs, cash):
    """Recalculate the conditional quote after the housing decision."""
    if obs.get("设备剩余天数", 0) > 0:
        return "已有设备，本次不另购设备。", {}
    price = obs["设备价"]
    credit = min(60, price // 2)
    # Formal windows expose all active regimes, sometimes several together.
    frozen = "信贷紧缩" in obs.get("生效中规则", {}) or "信贷紧缩" in obs.get(
        "当前事件", ""
    ).split("、")
    intro = f"设备价{price}币，"
    intro += "信贷紧缩暂停分期。" if frozen else f"分期上限{credit}币。"
    if frozen and cash < price + 35:
        return intro + "全款后不足35币，无法购置。", {}
    if cash < price - credit + 35:
        return (
            intro + f"首付至少{price - credit}币且须留35币，当前余额不足，无法购置。",
            {},
        )
    loan = credit if cash < price + 35 else 0
    deposit = price - loan
    quote = {
        "如购置设备首付": deposit,
        "后续欠款": loan,
        "首付后未发工资余额": cash - deposit,
    }
    if loan:
        arrears = "连续5期拖欠" if obs.get("规则修订43") else "连续两期拖欠"
        payment = (
            f"分期开放时首付{deposit}币，欠{loan}币。次日起通常每天最多还3币，"
            f"信贷紧缩时最多还18币，{arrears}会清算作坊。"
        )
    else:
        payment = f"全款支付{price}币，无新增设备欠款。"
    return intro + "无设备且通过投资审核才会购买。" + payment, quote


def terms(field, answer, obs, option, housing_confirmed):
    """Return one proposed action, without authorizing other draft fields."""
    proposal = {"原主选项": option}
    if field == "housing":
        price = obs["住房价"]
        proposal["行动"] = "购房"
        proposal["购房后可用现金"] = obs["现金"] - price
        upkeep = (
            "从今天起免租，仅每日缴1币自住房维护费，已有欠租仍需补交。"
            if obs.get("规则修订43")
            else "从今天起免租，已有欠租仍需补交。"
        )
        effect = (
            f"今天先全款支付{price}币购入自住房，购房时须留60币。"
            + upkeep
            + "若再购设备或发工资，余额还会减少。"
        )
    elif field == "crew":
        cash = obs["现金"]
        if housing_confirmed:
            cash -= obs["住房价"]
            proposal["此前已确认的购房支出"] = obs["住房价"]
            proposal["购房后可用现金"] = cash
        effect, quote = equipment(obs, cash)
        proposal["行动"] = "购置设备与招聘"
        proposal.update(quote)
        if "设备欠款" in obs.get("本人账本", {}):
            proposal["现有设备欠款"] = obs["本人账本"]["设备欠款"]
        duration = f"新合同计划{obs['合同天数']}天，" if "合同天数" in obs else ""
        if obs.get("库存", 0) >= 4 or (not quote and not obs.get("设备剩余天数")):
            effect += "本次不能招聘，仍可能自营或暂缓生产。"
        else:
            effect += (
                "有设备且符合开岗条件才招聘，人数和日薪未定。"
                f"{duration}履约期间每天自动先付工资再销售，滞销也要承担工资和生产投入。"
                "未招到人仍可能自营或暂缓生产。"
            )
    elif field == "pool":
        proposal["行动"] = "合作"
        effect = (
            "仅在无设备、自营开工且配对成功时生效。税前按各自销售额减生产投入计算，"
            "较高者向较低者支付差额的一半来平分收益，向下取整，最多付出当时全部现金。"
            "你可能收款，也可能付款。即使你亏损，若对方亏得更多，你仍可能付款。"
        )
    elif field == "aid":
        mode = answer["aid"]
        proposal["行动"] = mode
        effect = (
            "晚市后、晚饭前，按家庭分餐和到期承诺处理后的余餐计算。"
            "本人无需救助且余餐超过3餐才会转出。自留至少3餐，合计最多提供3餐。"
            "按救助规则匹配，每位受助者最多补到3餐，可能无需提供。"
        )
        if mode == "亲友赠餐":
            effect += "免费赠给符合条件的朋友、伴侣、父母或子女。"
        elif mode == "公共售餐":
            rate = (obs["食材单价"] + 2) // 3
            effect += (
                f"亲友援助后仍有需要才成交，公共机构每餐付{rate}币给你，"
                f"最多收入{3 * rate}币，受可用公款限制。"
            )
        else:
            raise ValueError("无法确认援助类型")
    else:
        raise ValueError("无法确认非社交事项")
    proposal["实际后果"] = effect
    return proposal
