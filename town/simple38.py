"""Structured, model-selected social signals and roster selection for 0.32."""

import json
import random
import re

from . import choice31, label32, launch28, neutral32, plain31, policy, reply39, social30
from . import choice44

SIGNALS = ("问候", "关心", "感谢", "鼓励", "祝贺", "道歉")
MOODS = ("平静", "开心", "期待", "感激", "难过", "担心", "生气", "疲惫")
MAX_PEOPLE = 3
PERSON_ACTIONS = (*social30.DIRECT, *social30.PAIR, "end", "split")
FORM_SYSTEM = (
    "你是青禾镇居民。按自己的处境和意愿选择，所有名单及选项次序均无优先级。"
    "定向互动可以单方发起，收到的互动仅供参考。只输出本步规定的JSON字段，禁止正文及额外说明。"
)


def person_number(value):
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str) and re.fullmatch(r"#?(?:0|[1-9][0-9]*)", value):
        return int(value.removeprefix("#"))
    raise ValueError("只填名单中的整数编号，不能填姓名或自行编写内容")


def action_menu(menu):
    """Keep one category for daily interaction so it has no extra draw positions."""
    menu["extras"].pop("to2", None)
    menu["extras"].pop("to3", None)
    if "mail" in menu["titles"]:
        menu["titles"]["mail"] = "日常互动"
    rng = random.Random("labels38/" + policy.fingerprint(menu["mapping"]))
    menu["signals"] = rng.sample(SIGNALS, len(SIGNALS))
    menu["moods"] = rng.sample(MOODS, len(MOODS))
    effects = {
        **neutral32.EFFECTS,
        "mail": "从名单选1至3人，发送一种动作和可选心情。动作有"
        + "、".join(menu["signals"]),
    }
    if "邀约规则" in menu["obs"]:
        effects.update(
            reply39.EFFECTS43 if menu["obs"].get("规则修订43") else reply39.EFFECTS
        )
    if menu["obs"].get("编号选择44"):
        menu["codes44"] = choice44.social_books(menu)
    return effects


def targets(menu, key):
    group = menu["groups"][key]
    if key in PERSON_ACTIONS:
        return {int(name.rsplit("#", 1)[1]): name for name in group}
    return dict(zip(group, menu["details"][key], strict=True))


def target_prompt(menu, key, roster, attempt):
    """Show only eligible entries. Do not include copied letters or an ineligible name."""
    obs = menu["obs"]
    people = key in PERSON_ACTIONS
    invitations = "邀约规则" in obs
    balanced43 = bool(obs.get("规则修订43"))
    effect = neutral32.EFFECTS[key]
    if invitations:
        effect = (reply39.EFFECTS43 if balanced43 else reply39.EFFECTS).get(key, effect)
    senders = {item[1] for item in obs["来信"]}
    recent = {item[1] for item in obs["本人最近发出"]}
    entries = []
    for number, label in roster.items():
        if people:
            name = label.rsplit("#", 1)[0]
            tags = []
            if label in senders:
                tags.append("来信")
            if label in recent:
                tags.append("最近联系")
            if key not in social30.DIRECT:
                tags.extend(
                    line
                    for line in menu["details"][key]
                    if line.endswith(f"（#{number}）")
                )
            entries.append(f"{number} {name}" + (" " + " ".join(tags) if tags else ""))
        else:
            entries.append(f"{number} {label}")
    if attempt > 1:
        random.Random(
            f"roster38/{policy.fingerprint(menu['mapping'])}/{attempt}"
        ).shuffle(entries)
    heading = "可选人物编号和姓名" if people else "可选项目或社团编号及说明"
    if key == "withdraw":
        heading = "可撤销邀约编号及说明"
    question = '如不合适，只回复 {"cancel":true}。'
    books = menu.get("codes44")
    if key == "mail":
        if books:
            question += (
                '执行时请按格式 {"to":"人物编号","act":"动作编号","mood":"心情编号"} 填写。'
                "只把占位文字替换成编号。to 选1至3个不同的人物编号，一人填一个数，多人填数组。"
                "act必选一个动作编号，mood可选一个心情编号。不选心情就省略。"
                "所有收件人收到同一表达。\nact " + choice44.labels(books["act"])
                + "\nmood " + choice44.labels(books["mood"])
                + "\n仅用 to、act 和可选的 mood。不写人名、消息或解释。"
            )
        else:
            question += (
                "否则 to 填1至3个不同的名单编号组成的数组，也可只填一个编号。"
                "act 必填，只选一个动作："
                + "、".join(menu["signals"])
                + "。mood 可省略，表示想传达的心情，选一个："
                + "、".join(menu["moods"])
                + "。所有收件人收到相同的动作和心情。只填 to、act、mood 三个字段，不填 content 或 message。"
                + (
                    "to 最多填3个编号；mood 不能填动作词，不填直接省略，切勿填null。"
                    if balanced43
                    else ""
                )
            )
    else:
        question += "否则只用 to 填一个名单编号，不填姓名。"
        if books:
            question += '按格式 {"to":"编号"}，把编号换成选中的一项。'
        no_outing = (
            ("friend", "home", "child", "give", "refer")
            if balanced43
            else ("friend",)
        )
        if (
            menu["outings"]
            and key in social30.PAIR
            and not (invitations and key in no_outing)
        ):
            if books:
                question += "可另填outing选一个活动编号。\n" + choice44.labels(books["outing"]) + "。"
            else:
                question += "可另填 outing 选一个活动：" + "、".join(menu["outings"]) + "。"
            if books:
                question += "不指定活动就省略 outing。"
            elif balanced43:
                question += "不选活动请直接省略 outing，切勿填null。"
            question += obs.get("双人活动效果", "")
    if attempt >= 3:
        question += f"这是第{attempt}次核对。选择范围仅限上表第一列编号。"
    return [
        {
            "role": "system",
            "content": FORM_SYSTEM,
        },
        {
            "role": "user",
            "content": (
                "已选行动 "
                + menu["titles"][key]
                + "。"
                + ("日常互动不产生交易。" if key == "mail" else effect + "。")
                + "\n"
                + heading
                + "\n"
                + "\n".join(entries)
                + "\n"
                + question
            ),
        },
    ]


def select(menu, key, personal, roster, raw):
    response = choice31.parse(raw)
    if set(response) == {"cancel"} and response["cancel"] is True:
        return {"pick": menu["groups"]["pass"][""], **personal}
    if response.get("cancel") is False:
        response.pop("cancel")
    if "codes44" in menu:
        # Only the two optional refinements can be blank. The person and
        # required signal still pass normal validation, including on replay.
        if key in ("date", "meet") and menu["outings"] and response.get("outing") is None:
            response.pop("outing", None)
        if key == "mail" and response.get("mood") is None:
            response.pop("mood", None)
        if "outing" in response and key not in ("date", "meet"):
            raise ValueError("仅见面或约会可选双人活动")
        choice44.translate(response, menu["codes44"])
    value = response.pop("to", None)
    if key == "mail":
        values = value if isinstance(value, list) else [value]
        ids = [person_number(item) for item in values]
        if not 1 <= len(ids) <= MAX_PEOPLE or len(set(ids)) != len(ids):
            raise ValueError("日常互动只能选1至3个不同的人")
        if any(number not in roster for number in ids):
            raise ValueError("有编号不在本次人物表，请重新选人或撤回")
        act = response.pop("act", None)
        if act not in SIGNALS:
            raise ValueError("act 请只填写一个列出的动作")
        mood = response.pop("mood", "")
        if response or (mood != "" and mood not in MOODS):
            raise ValueError("只可填 to、act 和列表里的一个 mood，不写正文")
        chosen = [roster[number] for number in ids]
        answer = {
            "pick": menu["groups"]["mail"][chosen[0]],
            "message": act + (" · " + mood if mood else ""),
            **personal,
        }
        for field, name in zip(("to", "to2", "to3"), chosen):
            answer[field] = name
        return answer
    if isinstance(value, list) and len(value) == 1:
        value = value[0]
    if key in PERSON_ACTIONS:
        number = person_number(value)
        if number not in roster:
            raise ValueError("该人物不在本次可选名单，请重选或撤回")
        target = roster[number]
    else:
        if type(value) is int:
            value = str(value)
        if not isinstance(value, str) or value not in roster:
            raise ValueError("只能选一个本次列出的编号或撤回")
        target = value
    if response.keys() - {"outing"}:
        raise ValueError("本行动不能加发附言或指定多人")
    return choice31.assemble(
        menu,
        key,
        personal,
        policy.encode({"to": target, **response}),
        plain=True,
        checked=True,
        verify_identity=True,
    )


def decide(view, menu, send, attempts):
    from . import menu32

    plain31.prepare(menu)
    effects = action_menu(menu)
    allowed = json.loads(view.messages[1]["content"])["可选顶层字段及合法值"]
    trace = []

    def finish(answer):
        return launch28.normalize(
            view, policy.encode(answer), view.mapping.values(), allowed
        )

    def ask(phase, render, decode):
        error = ""
        for attempt in range(1, attempts + 1):
            prompt = render(attempt)
            if error:
                prompt[0]["content"] += "上次选择未生效。" + error
            raw = send(phase, attempt, prompt)
            step = {
                "phase": phase,
                "attempt": attempt,
                "prompt": policy.fingerprint(prompt),
                "raw": raw,
            }
            trace.append(step)
            try:
                return decode(raw)
            except ValueError as exc:
                error = str(exc)
                step["error"] = error
        if phase.startswith("reply") and not all(
            isinstance(step["raw"], str) for step in trace if step["phase"] == phase
        ):
            raise ValueError("邀约回应重答未取得完整文本回执")
        return None

    def action_prompt(attempt):
        messages = menu32.action_prompt(menu, reverse=attempt % 2 == 0, effects=effects)
        messages[0]["content"] = FORM_SYSTEM
        if attempt > 1 and "codes44" not in menu:
            messages[1]["content"] += "\n只填 action，从以下选项选一个：" + "、".join(
                menu["titles"].values()
            )
        return messages

    def parse_action(raw):
        raw = label32.normalize(menu, raw, effects=effects)
        if "codes44" in menu:
            answer = choice44.translate(choice31.parse(raw), menu["codes44"])
            if answer.get("action") not in menu["titles"].values():
                raise ValueError("action只能填本页一个行动编号，不能用数组")
            raw = policy.encode(answer)
        return choice31.action_result(menu, raw)

    if "邀约规则" in menu["obs"]:
        reply39.collect(menu["obs"], ask)
    picked = ask("action", action_prompt, parse_action)
    if picked is None:
        return None, trace
    key, personal = picked
    if key in choice31.SINGLE:
        return finish(choice31.assemble(menu, key, personal, None)), trace
    roster = targets(menu, key)
    result = ask(
        "target",
        lambda n: target_prompt(menu, key, roster, n),
        lambda raw: finish(select(menu, key, personal, roster, raw)),
    )
    return result, trace
