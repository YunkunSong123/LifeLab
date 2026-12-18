"""Accept the exact printed label or the bare title, preserving all other fields."""

from . import choice31, policy


def normalize(menu, raw, *, effects=None):
    answer = choice31.parse(raw)
    text = answer.get("action")
    from . import menu32

    for key, title in menu["titles"].items():
        if text == "【" + title + "】" or (
            effects is not None and text == menu32.action_line(menu, key, effects)
        ):
            answer["action"] = title
            return policy.encode(answer)
    return raw
