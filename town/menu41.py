"""Numbered activity menus for a new study, preserving the 0.34 settlement semantics."""

import json
import random
from contextlib import contextmanager
from copy import deepcopy
from unittest.mock import patch

from . import (
    choice31,
    choice44,
    confirm33,
    daily40,
    launch28,
    policy,
    replay35,
    session33,
)

BASE_MISSES = confirm33.missed_fields


def missed_fields(row):
    fields = BASE_MISSES(row)
    if row.get("leisureMiss41"):
        fields.append("leisure")
    return fields


def activity_menu(key, names):
    if sorted(names) != sorted(daily40.OPTIONS):
        raise ValueError("原休闲菜单不完整")
    # Preserve the original independent shuffle of names. Codes carry no ranks.
    rng = random.Random(f"leisure41/{key}")
    codes = rng.sample(range(10, 100), len(names))
    return {str(code): name for code, name in zip(codes, names, strict=True)}


def prompt(key, original, number):
    """Render a fresh retry from the same observation, without conflicting pick-only text."""
    messages = deepcopy(original)
    obs = json.loads(messages[1]["content"])
    fields = obs["可选顶层字段及合法值"]
    codes = activity_menu(key, fields["leisure"])
    fields["leisure"] = [{"编号": code, "活动": title} for code, title in codes.items()]
    if "个人活动效果" in obs:
        from . import leisure42

        for item in fields["leisure"]:
            item["效果"] = leisure42.describe_item(item["活动"])
    system = messages[0]["content"]
    old = (
        "请同时填写pick和leisure。leisure从列表中选择一项，"
        "放弃主行动也可选，不想指定就填“不指定”。"
    )
    if old not in system or '"leisure":"活动名"' not in system:
        raise ValueError("休闲提示与登记不符")
    system = system.replace('"leisure":"活动名"', '"leisure":"两位编号"')
    system = system.replace(
        "编号替换为所选行动的三位编号字符串。",
        "pick填“选项”中所选行动的三位编号字符串。",
    ).replace(
        old,
        "leisure填休闲菜单中所选活动的两位编号字符串。"
        "请分别选一项，放弃主行动也可选休闲，不想指定就选“不指定”对应编号。"
        "职业、行动名不能填入leisure。"
        + (
            "“不指定”仅用于leisure，其他可选字段（如pool、housing、hours、extra等）无合适值时必须直接省略，切勿填写“不指定”或null。"
            if obs.get("规则修订43")
            else ""
        ),
    )
    # Use the original key so the rest of the observation stays unchanged.
    obs["个人休闲"] = (
        daily40.INSTRUCTION + "休闲菜单见“可选顶层字段及合法值”中的leisure。"
    )
    if "个人活动效果" in obs:
        obs["个人休闲"] = obs["个人休闲"].replace("自学计入学习。", "")
    if number > 1:
        system += (
            "上次未通过校验。请重新选择，pick只能用本次行动编号，"
            "leisure只能用本次休闲编号，其他可选字段无合适值就省略。"
        )
    if number >= 3:
        actions = [row["编号"] for row in obs["选项"]]
        system += f"本次pick可选{'、'.join(actions)}。leisure可选{'、'.join(codes)}。"
    if number >= 4:
        system += (
            f"这是第{number}次填写。请核对两份菜单，不要复制职业名称、日期或人名。"
        )
    messages[0]["content"] = system
    messages[1]["content"] = policy.encode(obs)
    return messages, codes


def translate(raw, codes):
    """Map only a code from this exact menu. An exact listed name still has its old meaning."""
    if not codes or not policy.valid_size(raw, None):
        return raw
    try:
        answer = choice31.parse(raw)
    except ValueError:
        return raw
    value = answer.get("leisure")
    if type(value) in (str, int) and str(value) in codes:
        answer["leisure"] = codes[str(value)]
        return policy.encode(answer)
    return raw


def unanimous_draft(validation, replies):
    """After eight invalid text replies, allow only a single bad leisure field."""
    view, choices, allowed = validation
    if len(replies) != launch28.MAX_ANSWERS or not allowed or "leisure" not in allowed:
        return None
    identical = None
    for raw in replies:
        if not policy.valid_size(raw, view.message_words):
            return None
        try:
            answer = choice31.parse(raw)
            value = answer.pop("leisure", None)
            if (
                type(value) not in (str, int)
                or value == ""
                or value in allowed["leisure"]
            ):
                return None
            reduced = launch28.normalize(
                view, policy.encode(answer), choices, allowed, typed_codes=True
            )
        except ValueError:
            return None
        if set(json.loads(reduced)) != set(answer):
            return None
        if identical is not None and identical != reduced:
            return None
        identical = reduced
    return identical


class MenuSession(session33.ContinuingSession):
    def __init__(self, world, plan, pool, send):
        self.metered_send = send
        super().__init__(world, plan, pool, self.send_menu)

    def request(self, route, messages, budget):
        # Context is thread-local. The existing session validates the semantic answer,
        # including every financial confirmation, before the engine can act on it.
        self.context.menu41 = None
        final = super().request(route, messages, budget)
        trace = self.context.menu41
        if trace:
            result = self.context.validation_result
            result["menu41"] = trace
            if trace.get("missing"):
                result["leisureMiss41"] = True
        return final

    def send_menu(self, key, route, messages):
        parts = key.split("/")
        if len(parts) != 5 or parts[3] not in ("work", "market"):
            return self.metered_send(key, route, messages)
        number = int(parts[-1])
        base = self.context.key
        view, _, allowed = self.context.validation
        numbered = json.loads(view.messages[1]["content"]).get("编号选择44")
        leisure = allowed and "leisure" in allowed
        if not leisure and not numbered:
            return self.metered_send(key, route, messages)
        messages, codes = prompt(base, view.messages, number) if leisure else (view.messages, {})
        books = {}
        if numbered:
            messages, books = choice44.daily_prompt(base, messages, codes, number)
        if self.context.menu41 is None:
            self.context.menu41 = {"codes": codes, "wire": []}
            if numbered:
                self.context.menu41["fields44"] = books
        trace = self.context.menu41
        if (number != len(trace["wire"]) + 1 or codes != trace["codes"]
                or books != trace.get("fields44", {})):
            raise ValueError("休闲请求序号或菜单不一致")
        raw = self.metered_send(key, route, messages)
        trace["wire"].append({"messagesHash": policy.fingerprint(messages), "raw": raw})

        def decode(reply):
            if numbered:
                return choice44.daily_reply(reply, {**books, "leisure": codes})
            return translate(reply, codes)

        if leisure and number == launch28.MAX_ANSWERS:
            replies = [decode(step["raw"]) for step in trace["wire"]]
            draft = unanimous_draft(self.context.validation, replies)
            if draft is not None:
                trace["missing"] = True
                return draft
        return decode(raw)

    def playback_context(self, key):
        result = super().playback_context(key)
        row = self.log[key]
        if "menu41" in row:
            codes = row["menu41"]["codes"]
            messages = prompt(key, row["messages"], 1)[0] if codes else row["messages"]
            if "fields44" in row["menu41"]:
                messages, _ = choice44.daily_prompt(key, messages, codes, 1)
            result["模型所见"] = json.loads(messages[1]["content"])
        return result


@contextmanager
def menu_rules():
    # Process-local hooks also apply to the old guard and offline replay readers.
    with (
        patch.object(confirm33, "missed_fields", missed_fields),
        patch.object(replay35, "session_for", lambda log: MenuSession),
    ):
        yield
