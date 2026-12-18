"""Remove the implication that only opting out keeps existing relationships."""

from . import menu32, plain31, social30

EFFECTS = {**menu32.EFFECTS, "pass": "本次不发起社交行动"}


def action_prompt(menu, reverse=False):
    return menu32.action_prompt(menu, reverse, effects=EFFECTS)


def retry_action(menu, reverse=False):
    """Offer complete one-field answers in the same order as the original menu."""
    from . import policy

    messages = action_prompt(menu, reverse)
    choices = [
        policy.encode({"action": item["行动"]}) for item in plain31.items(menu, reverse)
    ]
    messages[1]["content"] += (
        "\n上次没有得到可执行的行动。以下每行均是合法回复，请自主选择一行 JSON，勿加入说明和对象。\n"
        + "\n".join(choices)
    )
    return messages


def target_prompt(menu, key, reverse=False):
    if key not in social30.DIRECT:
        return menu32.target_prompt(menu, key, reverse)
    facts, direction = plain31.context(menu)
    names = list(menu["groups"][key])
    if reverse:
        names.reverse()
    options = "可选姓名和编号\n" + " / ".join(names)
    question = "这次已选【" + menu["titles"][key] + "】。" + EFFECTS[key] + "。\n"
    question += (
        "请从名单逐字复制一个姓名和#编号填入 to。相似姓名需逐字核对，姓、名和编号都要对应同一个人。"
        '如决定撤回，回复 {"cancel":true}。'
    )
    if key in social30.PROJECTS:
        question += "你是发起人，本次创建新项目，并非接受来信。合作成立后不再撤资，未售不退款。不得承诺规则以外的退款。"
    elif key == "askFood":
        question += "你是求餐人，收件人是你求助的对象。若想给人送餐请撤回，未写正文也能发送求餐请求。"
    elif key == "pledgeMeal":
        question += (
            "你是送餐人。若回应求餐，请核对来信中的发信人编号和收件人。也可主动送餐。"
        )

    if key == "mail":
        question += "否则只返回一个JSON对象，填写两个字符串字段。to 是完整收件人，message 是你自己写给这位收件人的中文信件全文。"
    else:
        question += "否则只返回一个JSON对象，必须填写字符串字段 to，可另填字符串字段 message 给对方留言。"
    return plain31.render(facts, options, direction, question)


def retry_target(menu, key, reverse=False):
    """After repeated errors, isolate the eligible targets from names in correspondence."""
    from . import policy

    choices = list(menu["groups"][key])
    if reverse:
        choices.reverse()
    if key in social30.DIRECT or key in social30.PAIR + ("end", "split"):
        # Preserve full context when writing letters, especially any received mail.
        messages = target_prompt(menu, key, reverse)
        if key not in social30.DIRECT:
            reduced = {
                **menu,
                "obs": {
                    k: v
                    for k, v in menu["obs"].items()
                    if k in ("本人", "日", "本人状况", "现金", "目标", "提示")
                },
            }
            messages = target_prompt(reduced, key, reverse)
        notice = "本次只能从下列人中选一位，来信人、历史对象未列出就不能选。"
    else:
        messages = target_prompt(menu, key, reverse)
        notice = "本次只能选本次行动对应的三位编号，不能用日期或人名。"
    examples = [policy.encode({"to": name}) for name in choices]
    if key == "mail":
        notice += "选择后必须另加message正文。"
    notice += "不愿选可撤回。仅输出一项。"
    messages[1]["content"] += (
        "\n" + notice + "\n" + "\n".join(examples + ['{"cancel":true}'])
    )
    return messages
