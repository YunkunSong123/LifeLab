"""Private, independent replies to previous invitations in the social window."""

import json
import random
from functools import partial

from . import choice31, policy

PAGE_SIZE = 12
EFFECTS = {
    "meet": "向一人邀约见面，可跨组。双方互选或对方接受后，按共同空闲时间安排见面",
    "friend": "向见过的人提议交友，可跨组。双方互选或对方接受后成为朋友，无需再次见面",
    "date": "向一位朋友邀约约会，可跨组。双方互选或对方接受后排期，实际赴约才计一次",
    "pass": "本次不主动发起社交，不改变已作出的回应",
}
RESPONSES = ("接受", "婉拒", "暂缓")


def pages(obs):
    invitations = obs.get("待回应邀约", [])
    numbers = [entry["编号"] for entry in invitations]
    if any(type(n) is not int or n < 0 for n in numbers) or len(numbers) != len(
        set(numbers)
    ):
        raise ValueError("邀约名单编号无效或重复")
    for offset in range(0, len(invitations), PAGE_SIZE):
        phase = "reply" if not offset else f"reply{offset // PAGE_SIZE + 1}"
        yield phase, invitations[offset : offset + PAGE_SIZE]


def prompt(obs, page, attempt):
    # Rotate answer order independently of the initiator's decision and model.
    rng = random.Random(
        policy.fingerprint([obs.get("本人"), obs.get("日"), page, attempt])
    )
    labels = "、".join(rng.sample(RESPONSES, len(RESPONSES)))
    facts = {
        key: obs[key]
        for key in ("本人", "日", "分钟", "本人状况", "精力", "目标", "邀约规则")
        if key in obs
    }
    return [
        {
            "role": "system",
            "content": "你是青禾镇居民。根据自己的处境和意愿独立回应，选项次序无优先级。"
            "只输出一个JSON对象，不加说明。",
        },
        {
            "role": "user",
            "content": policy.encode(facts)
            + "\n待回应邀约\n"
            + "\n".join(policy.encode(item) for item in page)
            + "\n本步只回应上表，不占用今天主动社交的机会。"
            "按编号分别决定。只用双引号括起的数字编号作键，每个值只填一个词，"
            + labels
            + "。省略某个编号表示暂缓该项，全部暂缓可填 {}。到期仍未回应的邀约自动失效。",
        },
    ]


def parse(page, raw):
    answer = choice31.parse(raw)
    ids = {str(entry["编号"]): entry["编号"] for entry in page}
    if answer.keys() - ids.keys():
        raise ValueError("只能用本页邀约的数字编号作键，不能填姓名或其他字段")
    result = {}
    for key, number in ids.items():
        value = answer.get(key, "暂缓")
        if value == "拒绝":
            value = "婉拒"
        if value not in RESPONSES:
            raise ValueError("每个编号的值只填一个列出的回应词")
        result[number] = value
    return result


def collect(obs, ask):
    """Each page has a separate metered key and retry count, even on replay."""
    summary = []
    for phase, page in pages(obs):
        replies = ask(phase, partial(prompt, obs, page), partial(parse, page))
        for item in page:
            decision = replies[item["编号"]] if replies else "技术未执行"
            summary.append([item["发起人"], item["类型"], decision])
    if summary:
        del obs["待回应邀约"]
        obs["本次邀约回应"] = summary


def _final_steps(row):
    return {
        step["phase"]: step
        for step in row.get("phases31", ())
        if step["phase"].startswith("reply")
    }


def missed(row):
    return any("error" in step for step in _final_steps(row).values())


def decisions(row):
    """Reconstruct only valid replies. Failed pages cannot authorize anything."""
    steps = _final_steps(row)
    if not steps:
        return {}
    obs = json.loads(row["messages"][1]["content"])
    decisions_by_actor = {}
    for phase, page in pages(obs):
        step = steps.pop(phase, None)
        if step is None:
            raise ValueError("邀约回应缺页")
        if "error" not in step:
            decisions_by_actor.update(parse(page, step["raw"]))
    if steps:
        raise ValueError("邀约回应超出名单范围")
    return decisions_by_actor
