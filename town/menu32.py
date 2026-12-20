"""Show each social action once, with its consequence and the same response schema."""

from . import plain31, policy

# The names and their meanings come from choice31 and the settlement rules.
# Keep one entry per action type even when many residents can be contacted.
EFFECTS = {
    "withdraw": "撤销自己发出的邀约，或取消双方已约好但未进行的活动",
    "mail": "给一人传达自己的话，下步写正文，不自动交易或约见",
    "askFood": "请对方提供餐食，是否获得食物由对方决定",
    "askWork": "请对方介绍工作岗位，本人是求职者",
    "askCare": "因病请对方帮忙，收到请求不自动提供照护",
    "jobLead": "把自己的用工消息发给对方，供明日求职参考",
    "pledgeMeal": "明日晚市后自动给对方一餐，缺餐会违约",
    "pledgeCash": "明日晚市后自动给对方5币，余额不足会违约",
    "film": "发起短片放映项目，对方接受时各出1币",
    "preserve": "发起果酱教学项目，对方接受时各出1币",
    "pass": "本次不发起社交行动，保留已有关系与承诺",
    "meet": "向一人提出当面交流，互选后见面",
    "friend": "向一人提出成为朋友，双方都同意才成立",
    "end": "单方面结束与一人的朋友关系",
    "date": "向一人提出约会，双方都同意才算一次",
    "home": "提议与伴侣同住，双方都同意才生效",
    "child": "提议与伴侣共同养育孩子，须双方同意并符合条件",
    "split": "单方面结束与当前伴侣的关系",
    "give": "互选见面后给对方5币，需有足够余额",
    "refer": "互选见面后向对方提供工作引荐",
    "accept": "同意现有项目邀请，双方具备条件时各付1币",
    "buy": "购买他人项目的一次服务，成交付4币",
    "join": "成为一个已有社团的成员",
    "found": "选择社团类型并成为新社团的成员",
    "leave": "结束当前社团的成员资格",
    "vote": "至少两人且过半支持时，每位有效支持者付2币",
}


def action_line(menu, key, effects=EFFECTS):
    line = "【" + menu["titles"][key] + "】" + effects[key]
    if key in ("friend", "date", "end", "home", "child", "split", "give", "refer"):
        line += "。可选 " + "、".join(menu["groups"][key])
    return line


def action_prompt(menu, reverse=False, *, effects=EFFECTS):
    facts, direction = plain31.context(menu)
    names = {title: key for key, title in menu["titles"].items()}
    # Identity and project details stay in a fixed reference section, never
    # reordered when the action list is reversed.
    people = {}
    opportunities = []
    for key, details in menu["details"].items():
        if key in ("accept", "buy", "join", "found", "withdraw"):
            opportunities.extend(details)
        for detail in details:
            if " · " in detail:
                _, description = detail.split(" · ", 1)
                people[description] = None
    if people:
        heading = (
            "可联系对象资料" if "邀约规则" in menu["obs"] else "现场可联系对象资料"
        )
        facts += "\n" + heading + "\n" + "\n".join(people)
    if opportunities:
        heading = (
            "邀约、项目及社团资料" if "withdraw" in menu["groups"] else "项目及社团资料"
        )
        facts += "\n" + heading + "\n" + "\n".join(opportunities)
    rows = []
    books = menu.get("codes44", {})
    codes = {title: code for code, title in books.get("action", {}).items()}
    for item in plain31.items(menu, reverse):
        title = item["行动"]
        key = names[title]
        prefix = codes[title] + " " if codes else ""
        rows.append(prefix + action_line(menu, key, effects))
    question = (
        "在这些行动中，哪一项符合你此刻想做的事？请读完全部选项再决定。"
        "本步只选行动，所需的对象与内容下步再决定。"
        "将一项【】内的名称原样填入 action，不含括号。\n"
        'Return JSON only: {"action":"行动名称"}'
    )
    if codes:
        question = (
            '单选一项。只返回一个JSON对象，格式为{"action":"编号"}。'
            "把编号换成选中行动左侧的一个编号，不用数组。选人或项目放在下一步。"
        )
    if menu["extras"]:
        extras = {
            name: [{"编号": n, "选项": v} for n, v in books[name].items()]
            if name in books else values
            for name, values in menu["extras"].items()
        }
        question += "\n允许另填以下个人字段，不变时省略。" + policy.encode(extras)
    return plain31.render(facts, "可选行动\n" + "\n".join(rows), direction, question)


def target_prompt(menu, key, reverse=False):
    # Carry the chosen terms forward even if the first prompt is no longer visible.
    from . import social30

    if key in social30.DIRECT:
        menu = {**menu, "obs": {**menu["obs"], "本次行动后果": EFFECTS[key]}}
    return plain31.target_prompt(menu, key, reverse)
