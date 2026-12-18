"""Keep correspondence history without prompting the author to copy the last letter."""

import unicodedata

from . import policy

WINDOW = 7
RULES = (
    "送达不代表已回复，寄信本身不会降低社交需要。根据新来信和今天的实际变化决定是否联系。"
    "同一人近7天收到过的相同正文不能重发，只改标点或空格也算重复。"
    "除写信外可省略正文。求助、承诺仍可另行发起。同一双方有待接受或在售的同类项目时不能重复邀请。"
)
REPEAT = "重复正文，近7天已向同一人发过相同内容"
ACTIVE = "项目在途，双方已有同类邀请或在售项目"


def digest(text):
    if not text.strip():
        return None
    body = unicodedata.normalize("NFKC", text).casefold()
    # Preserve signs and separators within numbers, e.g. 1.5 versus 15.
    letters = []
    for i, char in enumerate(body):
        if char.isspace() or unicodedata.category(char) == "Cf":
            continue
        if unicodedata.category(char).startswith("P") and (
            char not in ".,:-/" or not body[i + 1 : i + 2].isdigit()
        ):
            continue
        letters.append(char)
    return policy.fingerprint("".join(letters) or body.strip())


def recent(person, day):
    return [entry for entry in person.get("outbox37", []) if day - entry[0] <= WINDOW]


def repeated(entries, recipient, text):
    signature = digest(text)
    return signature and any(
        name == recipient and signature == sent for _, name, sent in entries
    )


def active(world, actor):
    """Include both directions. An active project can finish today, after this decision."""
    for item in world.get("projects30", {}).values():
        if (
            actor in item["team"]
            and item["status"] in ("邀请", "在售")
            and world["day"] <= item["until"]
        ):
            left, right = item["team"]
            yield (right if actor == left else left), item


def blocked(world, actor, title):
    return {peer for peer, item in active(world, actor) if item["title"] == title}


def annotate(world, person, obs):
    from .social30 import label

    obs["通信规则"] = RULES
    obs["来信状态"] = "本轮新展示，可能含续页" if obs["来信"] else "本轮无新信"
    if not person.get("unread30"):
        obs["上次已读来信"] = [entry[:3] for entry in obs["来信"]]
        obs["来信"] = []
        obs["来信状态"] = "本轮无新信"
    obs["进行中的合作"] = [
        [label(world["people"][peer]), item["title"], item["status"], item["until"]]
        for peer, item in active(world, person["id"])
    ]
    # Internal verification data is stripped in choice31.build before rendering.
    obs["_outbox37"] = recent(person, world["day"])
