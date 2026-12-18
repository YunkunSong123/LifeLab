"""Clarify the two parties and dates in visible social records only."""

from . import social30

ACTIONS = {title: key for key, title in social30.DIRECT.items()}
GIFTS = {"pledgeCash": "5币", "pledgeMeal": "一餐"}


def _title(title, day, sender, recipient, *, pending=False):
    base = title.removesuffix("（续）")
    key = ACTIONS.get(base)
    if key in GIFTS:
        due = day if pending else day + 1
        transfer = f"第{due}日晚市后由{sender}向{recipient}赠送{GIFTS[key]}"
        if pending:
            shown = "待自动履约，" + transfer + "，以实际结算为准"
        else:
            shown = "原承诺，" + transfer + "。本信不表示仍待履约"
    elif key in social30.PROJECTS:
        shown = (
            f"{sender}曾邀请{recipient}合办{social30.PROJECTS[key]}，"
            f"原接受期第{day + 1}日至第{day + 3}日，合作成立时双方各付1币，不退款，未售自担损失"
        )
    elif key == "askFood":
        shown = f"{sender}向{recipient}求餐，仅请求，不自动赠餐"
    elif key == "askWork":
        shown = f"求职者{sender}请{recipient}帮忙找工作，不代表录用"
    elif key == "askCare":
        shown = f"{sender}向{recipient}请求病中照护，不自动安排"
    elif key == "jobLead":
        shown = (
            f"{sender}向{recipient}分享用工消息，供第{day + 1}日求职参考，不代表录用"
        )
    elif key == "mail":
        shown = "普通信件，不自动产生交易"
    else:
        return title
    return shown + title[len(base) :]


def clarify(obs):
    """Replace display rows because inbox and sent rows may alias the saved world."""
    actor = obs["本人"]
    obs["来信"] = [
        [day, sender, _title(title, day, sender, actor), text]
        for day, sender, title, text in obs["来信"]
    ]
    obs["本人最近发出"] = [
        [day, peer, _title(title, day, actor, peer), summary]
        for day, peer, title, summary in obs["本人最近发出"]
    ]
    obs["待履约"] = [
        [due, sender, peer, _title(title, due, sender, peer, pending=True)]
        for due, sender, peer, title in obs["待履约"]
    ]
