"""Check the model's chosen person independently of settlement and delivery."""

import re

from . import choice31, engine, social30

OFFLINE = social30.PAIR + ("end", "split")


def verify_peer(world, choice, row, answer):
    """Compare the successful target reply with the peer at the executed index."""
    pick = answer["pick"]
    if not pick.startswith(OFFLINE):
        return None

    trace = row.get("phases32", row.get("phases31", []))
    targets = [
        record
        for record in trace
        if record.get("phase") == "target" and "error" not in record
    ]
    if len(targets) != 1:
        raise ValueError("线下行动缺少唯一的有效对象回答")
    name = choice31.parse(targets[0].get("raw")).get("to")
    if world.get("cfg", {}).get("simple38"):
        from .simple38 import person_number

        if isinstance(name, list) and len(name) == 1:
            name = name[0]
        index = person_number(name)
        if not 0 <= index < len(world["people"]):
            raise ValueError("现场对象编号越界")
        name = social30.label(world["people"][index])
    action = re.fullmatch(r"([a-z]+)([0-9]+)", pick)
    if not action or action[1] not in OFFLINE or not isinstance(name, str):
        raise ValueError("线下行动或对象格式不符")
    if choice.get("pick", pick) != pick:
        raise ValueError("线下结算行动与回答不符")
    try:
        peer = int(name.rsplit("#", 1)[1])
        if peer < 0 or social30.label(world["people"][peer]) != name:
            raise ValueError("线下对象姓名或编号不符")
        actual = choice["peers"][int(action[2])][0]
    except (IndexError, KeyError, TypeError) as exc:
        raise ValueError("线下对象或结算索引缺失") from exc
    if type(actual) is not int or actual != peer:
        raise ValueError("线下结算对象与模型选定的对象不符")
    return peer


def check_message(name, text):
    """Only a salutation identifies the addressee. Other names may be references."""
    if not text:
        return
    if re.sub(r"[\W_]", "", text) in (
        "写给收件人的信",
        "本人写给对方的正文",
        "自己写的正文",
    ):
        raise ValueError("不能发送示例占位文字，请自己写信或撤回")

    opening = re.sub(
        r"^(?:(?:你好|您好|嗨|亲爱的|致)[，,！!：:\s]*)+", "", text.strip()
    )
    match = re.match(
        r"([\u3400-\u9fff]{2,3}[0-9]*)(?:[ \t]*[（(]?[#＃]([0-9]+)[）)]?)?"
        r"(?=$|[，,。：:！!\s]|你好|您好)",
        opening,
    )
    if not match:
        return
    addressee, number = match.groups()
    if number is not None:
        mismatch = f"{addressee}#{number}" != name
    else:
        # Without an ID, ordinary words before a comma are not necessarily names.
        known = (
            addressee[0] in engine.NAMES
            and addressee[1:].rstrip("0123456789") in engine.GIVEN
        )
        mismatch = known and addressee != name.rsplit("#", 1)[0]
    if mismatch:
        raise ValueError("开头称呼与所选收件人不符，请核对姓名和编号或撤回")


def check_direction(obs, key, who, text):
    """Request a fresh choice on a concrete conflict. Never choose a new addressee."""
    if key not in ("askFood", "pledgeMeal", "film", "preserve"):
        return
    if any(c in text for c in '“”「」『』"'):
        return
    if key == "askFood":
        if re.search(
            r"我(?:可以|能|会|愿意|愿|可以为您|愿为你)?(?:给你|给您|为你|为您|向你|向您)?"
            r"(?:提供|送给你|送给您|赠送|赠给你|赠给您|送你|送您|准备)"
            r"(?:一份|一顿|一|些|1份)?(?:食物|饭|餐|吃的|简餐)",
            text,
        ) and not re.search(
            r"(?:请你|请您|能否|能不能|能给我|希望你|希望您).{0,8}(?:给我|提供|送我|分我)",
            text,
        ):
            raise ValueError(
                "本项是向对方求餐，正文却表示自己给对方食物。请核对本意或撤回"
            )
    elif key == "pledgeMeal":
        replying = re.search(
            r"(?:看到|收到|读到|回应|回复|答复|答应|响应).{0,6}(?:你|您).{0,8}(?:请求赠餐|求餐|要饭|求助送餐)",
            text,
        )
        senders = {
            sender
            for _, sender, title, _ in obs.get("来信", [])
            if "求餐" in title or title == "请求赠餐"
        }
        if replying and senders and who not in senders:
            raise ValueError(
                "正文称在回应对方的求餐，当前求餐来信来自其他人。请核对姓名编号、原话或撤回"
            )
    elif re.search(
        r"我(?:也|愿意|可以|决定|同意|想)?接受(?:你|您|并出|邀|这)", text
    ) and not re.search(
        r"我(?:也|想|要|准备|打算)?(?:邀请|发起)|请你参加|请您参加", text
    ):
        raise ValueError("本项将发起新项目，不能用来接受已有邀请。请核对或撤回")


def pledge_text(name, text):
    """Normalize only explicit sender/recipient phrases for the pledge check."""
    # Keep quoted third-party offers separate from the actor's own commitment.
    clauses = re.split(r"[，,。！!？?；;\n]", text)
    own = []
    for clause in clauses:
        if re.match(
            r"^\s*(?:他|她|他们|她们)(?:会|将|要|打算|准备)?(?:赠|给|送|转|支付|提供)",
            clause,
        ):
            continue
        # Only an explicit first-person gift to an identified beneficiary.
        # Do not infer a target from quoted material or a passing reference.
        gift = re.fullmatch(
            r"\s*我(?:明天|明晚|明日)?(?:会|将|要|打算|准备)?"
            r"把(?:[5五]币|[1一]餐)(?:赠给|送给|转给)"
            r"([\u3400-\u9fff]{2,3}[0-9]*#[0-9]+)\s*",
            clause,
        )
        if gift and gift[1] != name:
            raise ValueError("正文中的受赠人和实际对象不同，请核对或撤回")
        clause = clause.replace(name, "你").replace(name.rsplit("#", 1)[0], "你")
        clause = re.sub(
            r"不(?:打算|准备|计划|愿意|想要|想)(?=赠|给|送|转|支付|提供)", "不", clause
        )
        own.append(clause)
    return "，".join(own)
