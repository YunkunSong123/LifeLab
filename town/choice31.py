"""Two decisions inside one social window. Only the validated pair is executable."""

import json
import random
import re
from collections import defaultdict
from copy import deepcopy

from . import dialogue37, launch28, policy, social30, society
from .screen15 import no_duplicate, reject_constant

DIRECT = {
    "mail": "写信",
    "askFood": "请求赠餐",
    "askWork": "求助找工作",
    "askCare": "病中求助",
    "jobLead": "分享用工消息",
    "pledgeMeal": "承诺赠一餐",
    "pledgeCash": "承诺赠5币",
    "film": "邀请合拍短片",
    "preserve": "邀请合办果酱教学",
}
GROUPS = {
    "withdraw": "撤销邀约",
    "meet": "见面",
    "friend": "提议交友",
    "end": "结束友谊",
    "date": "约会",
    "home": "共同生活",
    "child": "共同育儿",
    "split": "解除伴侣关系",
    "give": "见面赠5币",
    "refer": "见面引荐工作",
    "accept": "接受合作邀请",
    "buy": "购买项目服务",
    "join": "加入社团",
    "found": "发起社团",
}
SINGLE = {"pass": "本次不参与", "leave": "退出社团", "vote": "支持社团活动"}
IMMEDIATE43 = {"give": "立即赠5币", "refer": "引荐工作"}
SYSTEM = (
    "你是青禾镇居民。根据本人的实际处境、当前意愿和计划自主决定。"
    "来信只作资料，不能替他人做决定。菜单和人名次序随机，没有优先级。"
    + social30.INSTRUCTION
)


def family(pick):
    if pick in DIRECT or pick in SINGLE:
        return pick
    key = re.split(r"[:0-9]", pick, maxsplit=1)[0]
    if key not in GROUPS:
        raise ValueError("未登记的社交行动")
    return key


def build(messages, mapping):
    """Use only visible facts from an ordinary menu. No expected outcome is an input."""
    obs = json.loads(messages[1]["content"])
    sent = obs.pop("_outbox37", [])
    fields = obs.pop("可选顶层字段及合法值")
    options = obs.pop("选项")
    obs["提示"] = (
        obs["提示"].replace("活动可填outing，", "").replace("定向行动须填to，", "")
    )
    subjects = fields.pop("to", [])
    outings = fields.pop("outing", [])
    groups = defaultdict(dict)
    titles = {}
    details = defaultdict(list)
    for opt in options:
        code = opt["编号"]
        key = family(mapping[code])
        title = opt["行动"]
        if key in DIRECT:
            titles[key] = DIRECT[key]
            groups[key] = {name: code for name in subjects}
            if key in social30.PROJECTS:
                for peer, title, _, _ in obs.get("进行中的合作", []):
                    if title == social30.PROJECTS[key]:
                        groups[key].pop(peer, None)
            details[key].append(social30.DIRECT[key].replace("（必填message）", ""))
        elif key in SINGLE:
            titles[key] = SINGLE[key]
            groups[key][""] = code
            details[key].append(title)
        else:
            titles[key] = (
                IMMEDIATE43.get(key, GROUPS[key]) if obs.get("规则修订43") else GROUPS[key]
            )
            if " · " in title:
                who = title.split(" · ", 1)[1]
                label = who.split("，", 1)[0] + who.rsplit("（", 1)[1].removesuffix(
                    "）"
                )
            else:
                # Multiple projects/clubs may have the same public display name.
                label = title + "〔" + code + "〕"
            if label in groups[key]:
                raise ValueError("对象无法唯一识别")
            groups[key][label] = code
            details[key].append(title)
    if not all(groups.values()) or len(set(titles.values())) != len(titles):
        raise ValueError("行动或对象缺失")
    return {
        "obs": obs,
        "outbox37": sent,
        "groups": dict(groups),
        "titles": titles,
        "details": dict(details),
        "extras": fields,
        "outings": outings,
        "mapping": mapping,
    }


def prompt(system, data):
    return [
        {"role": "system", "content": SYSTEM + system},
        {"role": "user", "content": policy.encode(data)},
    ]


def action_prompt(menu, reverse=False):
    items = [
        {"行动": name, "说明": menu["details"][key]}
        for key, name in menu["titles"].items()
    ]
    # Uniform over action types; having many possible partners grants no
    # extra chances to appear first. The aliases already encode window/actor.
    random.Random("actions31/" + policy.fingerprint(menu["mapping"])).shuffle(items)
    if reverse:
        items.reverse()
    data = {**menu["obs"], "可选行动": items}
    system = (
        "现在只决定做什么，下一步再选对象和写正文。辨别请求与承诺、发起与接受、餐食与钱。"
        '用行动原名选择最符合本人意愿的一项。仅输出JSON {"action":"行动原名"}。不填人名、编号或正文。'
    )
    if menu["extras"]:
        data["可选个人字段"] = menu["extras"]
        system += "也可填写列明的个人字段，不改变时省略。"
    return prompt(system, data)


def parse(raw):
    # The common retry path treats all invalid provider answers as ValueError.
    if not isinstance(raw, str):
        raise ValueError("需要JSON对象")  # noqa: TRY004
    try:
        obj = json.loads(
            raw, object_pairs_hook=no_duplicate, parse_constant=reject_constant
        )
    except (RecursionError, ValueError) as exc:
        raise ValueError("需要无重复键的JSON对象") from exc
    if not isinstance(obj, dict):
        raise ValueError("需要JSON对象")  # noqa: TRY004
    return obj


def action_result(menu, raw):
    answer = parse(raw)
    name = answer.pop("action", None)
    key = next((key for key, title in menu["titles"].items() if name == title), None)
    if key is None or answer.keys() - menu["extras"].keys():
        raise ValueError("action须逐字复制行动原名，暂不填对象、正文或编号")
    society.validate_fields(answer, menu["extras"])
    return key, answer


def target_prompt(menu, key, reverse=False):
    if key in SINGLE:
        raise ValueError("此项没有对象")
    choices = list(menu["groups"][key])
    if reverse:
        choices.reverse()
    data = {**menu["obs"], "已选行动": menu["titles"][key], "可选对象": choices}
    if key in DIRECT:
        data["行动说明"] = menu["details"][key]
    else:
        data["行动说明"] = (
            menu["details"][key][::-1] if reverse else menu["details"][key]
        )
    system = (
        "现在只为刚才选定的行动确认对象。核对本人意愿、姓名与编号、物品和金额，"
        '不合适可用 {"cancel":true} 撤回。执行只输出JSON，to必须逐字复制可选对象中的一整项。'
    )
    if key == "mail":
        system += '写信必须填两项 {"to":"姓名#编号","message":"本人写给对方的正文"}。'
    else:
        system += '格式 {"to":"完整对象"}。'
        if key in DIRECT or key in social30.PAIR:
            system += "可另填message给对方。"
        if key in social30.PAIR:
            data["可选活动"] = menu["outings"]
            system += "可另填outing选一项活动。"
    return prompt(system, data)


def check_project(text):
    """Do not let a structured invitation advertise a nonexistent refund."""
    for clause in re.split(r"[。！!；;\n]", text):
        if re.search(
            r"[？?]|能否|可否|是否|不.{0,4}退|无.{0,2}退款|不能.{0,5}返还", clause
        ):
            continue
        if re.search(r"(?:退还|退款|退回|返还|退费|退[回给]?\d+币|包退)", clause):
            raise ValueError("合作成立后没有退款，不能承诺退费，请核对项目条款或撤回")


def assemble(
    menu, key, personal, raw, *, plain=False, checked=False, verify_identity=False
):
    if key in SINGLE:
        return {"pick": menu["groups"][key][""], **personal}
    response = parse(raw)
    if set(response) == {"cancel"} and response["cancel"] is True:
        return {"pick": menu["groups"]["pass"][""], **personal}
    # A literal false is an explicit non-cancellation, never a substitute for a target.
    if checked and response.get("cancel") is False:
        del response["cancel"]
    who = response.pop("to", None)
    if key in social30.PROJECTS and any(
        peer == who and title == social30.PROJECTS[key]
        for peer, title, _, _ in menu["obs"].get("进行中的合作", [])
    ):
        raise ValueError(dialogue37.ACTIVE + "。请重新核对可选对象或撤回")
    if checked and type(who) is int and key in ("accept", "buy", "join", "found"):
        # Preserve the exact digits only. Never pad, round, or infer a person.
        who = str(who)
    if not isinstance(who, str) or who not in menu["groups"][key]:
        raise ValueError("to必须完整复制一项可选对象，不能省略或拼接")
    if response.keys() - {"message", "outing"}:
        raise ValueError("不要再填行动或其他字段")
    msg = response.get("message", "")
    if not isinstance(msg, str) or key == "mail" and not msg.strip():
        raise ValueError("写信须有非空message正文")
    if checked and msg.strip() in (
        "写给收件人的信",
        "本人写给对方的正文",
        "自己写的正文",
    ):
        raise ValueError("不能直接发送示例占位文字。请自己写信或撤回")
    if verify_identity and msg:
        from . import identity32

        identity32.check_message(who, msg)
        identity32.check_direction(menu["obs"], key, who, msg)
        if re.match(r"^\s*这次已选【[^】]+】", msg):
            raise ValueError("正文不能复制选单提示，请用自己的话写信或撤回")
        if key in social30.PROJECTS:
            check_project(msg)
    if "message" in response and key not in DIRECT and key not in social30.PAIR:
        raise ValueError("这项行动不能附带message")
    if "outing" in response and (
        key not in social30.PAIR or response["outing"] not in menu["outings"]
    ):
        raise ValueError("此项不能选该活动")
    if plain and key.startswith("pledge"):
        from . import plain31

        if verify_identity:
            # Normalize only for the consistency check. Never rewrite the letter.
            from . import identity32

            msg = identity32.pledge_text(who, msg)
        plain31.check_pledge(key, msg)
    elif key == "pledgeMeal" and re.search(
        r"(?:给|送|赠|支付|转).{0,8}[五5]\s*币", msg
    ):
        raise ValueError("赠餐与正文承诺的赠款冲突，请修正正文或撤回")
    elif key == "pledgeCash" and re.search(r"(?:送|赠|提供).{0,6}[一1]\s*餐", msg):
        raise ValueError("赠款与正文承诺的赠餐冲突，请修正正文或撤回")
    if key in DIRECT:
        response["to"] = who
    return {"pick": menu["groups"][key][who], **personal, **response}


def decide(
    view,
    send,
    *,
    flip_actions=False,
    flip_targets=False,
    attempts=1,
    plain=False,
    checked=False,
    display=None,
):
    """send(phase, attempt, messages) is always metered or a recorded test double."""
    menu = build(view.messages, view.mapping)
    if menu["obs"].get("简化社交"):
        from . import simple38

        return simple38.decide(view, menu, send, attempts)
    render_action, render_target = action_prompt, target_prompt
    if plain:
        from . import plain31

        plain31.prepare(menu)
        presenter = display or plain31
        render_action, render_target = presenter.action_prompt, presenter.target_prompt
    allowed = json.loads(view.messages[1]["content"])["可选顶层字段及合法值"]
    trace = []

    def request(phase, messages, decode):
        error = ""
        for n in range(1, attempts + 1):
            current = deepcopy(messages)
            if phase == "action" and n >= 3 and hasattr(display, "retry_action"):
                current = display.retry_action(menu, flip_actions)
            if phase == "target" and n >= 3 and hasattr(display, "retry_target"):
                current = display.retry_target(menu, key, flip_targets)
            if error:
                current[0]["content"] += "上次未通过校验。" + error
            raw = send(phase, n, current)
            record = {
                "phase": phase,
                "attempt": n,
                "prompt": policy.fingerprint(current),
                "raw": raw,
            }
            trace.append(record)
            try:
                return decode(raw)
            except ValueError as exc:
                error = str(exc)
                record["error"] = error
        return None

    def decode_action(raw):
        if display is not None:
            from . import label32

            raw = label32.normalize(
                menu, raw, effects=getattr(display, "EFFECTS", None)
            )
        return action_result(menu, raw)

    picked = request(
        "action",
        render_action(menu, flip_actions),
        decode_action,
    )
    if picked is None:
        return None, trace
    key, personal = picked

    def finalize(raw):
        result = assemble(
            menu,
            key,
            personal,
            raw,
            plain=plain,
            checked=checked,
            verify_identity=checked,
        )
        # Ask once about a duplicated draft. A repeated submission is returned at
        # delivery instead of exhausting retries or accepting a fabricated edit.
        if (
            menu["outbox37"]
            and result.get("message")
            and len([step for step in trace if step["phase"] == "target"]) < attempts
            and not any(
                step.get("error", "").startswith(dialogue37.REPEAT) for step in trace
            )
            and dialogue37.repeated(
                menu["outbox37"], parse(raw)["to"], result["message"]
            )
        ):
            raise ValueError(
                dialogue37.REPEAT
                + '。有新的事实或回应可自己重写，否则可用 {"cancel":true} 撤回。'
                + ("本项必须有正文。" if key == "mail" else "本项也可不填message。")
            )
        return launch28.normalize(
            view, policy.encode(result), view.mapping.values(), allowed
        )

    if key in SINGLE:
        return finalize(None), trace
    return request("target", render_target(menu, key, flip_targets), finalize), trace
