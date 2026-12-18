"""One social opportunity, with separate metered action and target requests."""

import json
from collections import defaultdict

from . import (
    choice31,
    cognition17,
    confirm33,
    crisis29,
    identity32,
    launch28,
    neutral32,
    policy,
    social30,
)


def _miss_placeholder(view, trace):
    """Called only after decide exhausted one phase. Discard even private draft fields."""
    phase = trace[-1]["phase"]
    failed = [step for step in trace if step["phase"] == phase]
    if len(failed) != launch28.MAX_ANSWERS or not confirm33.exhausted_formats(failed):
        raise ValueError("社交重答缺少完整文本回执，保留日初存档")
    options = json.loads(view.messages[1]["content"])["选项"]
    codes = [opt["编号"] for opt in options if view.mapping[opt["编号"]] == "pass"]
    if len(codes) != 1:
        raise ValueError("社交菜单没有唯一的不参与编号")
    return policy.encode({"pick": codes[0]})


class Session(crisis29.Session):
    allow_format_miss = False

    def request(self, route, messages, budget):
        view, _, _ = self.context.validation
        key = self.context.key
        if not key.endswith("/social") or view.message_words != policy.UNLIMITED:
            return super().request(route, messages, budget)
        if (
            self.settling
            or budget is not None
            or view.budget is not None
            or messages != view.messages
        ):
            raise ValueError("社交请求不符合登记")

        def send(phase, number, prompt):
            return self.send(f"{key}/{phase}/{number}", route, prompt)

        raw, trace = choice31.decide(
            view,
            send,
            attempts=launch28.MAX_ANSWERS,
            plain=True,
            checked=True,
            display=neutral32,
        )
        if raw is None and self.allow_format_miss is not True:
            raise ValueError(f"{key} 连续无效回答，保留日初存档，不替居民选择")
        self.context.validation_result = {
            "answerNumber": len(trace),
            "phases31": trace,
        }
        if raw is None:
            raw = _miss_placeholder(view, trace)
            self.context.validation_result["socialMiss36"] = trace[-1]["phase"]
        return raw

    def close_day(self, w):
        super().close_day(w)
        if w["cfg"].get("social30"):
            verify_day(w, self.log)

    def playback_context(self, key):
        result = super().playback_context(key)
        if key.endswith("/social") and "phases31" in self.log[key]:
            _, prompts = replay(self.log[key])
            result["模型所见"] = prompts
        return result


def replay(row):
    """Reconstruct actual prompts from the stored menu. Never call the provider."""
    view = cognition17.Presentation(
        row["messages"], row["mapping"], None, policy.UNLIMITED
    )
    trace = row.get("phases31", [])
    prompts = []

    def fetch(phase, number, messages):
        if len(prompts) >= len(trace):
            raise ValueError("缺少社交分步记录")
        recorded = trace[len(prompts)]
        prompts.append(messages)
        return recorded["raw"]

    raw, rebuilt = choice31.decide(
        view,
        fetch,
        attempts=launch28.MAX_ANSWERS,
        plain=True,
        checked=True,
        display=neutral32,
    )
    if "socialMiss36" in row:
        if (
            raw is not None
            or "confirmation33" in row
            or row["socialMiss36"] != rebuilt[-1]["phase"]
            or row.get("answerNumber") != len(rebuilt)
        ):
            raise ValueError("社交未执行标记与分步回答不符")
        raw = _miss_placeholder(view, rebuilt)
    elif raw and "confirmation33" in row:
        from . import limited34, scope34

        raw, additional = scope34.replay(
            view, "social", raw, row["confirmation33"], protocol=limited34
        )
        prompts.extend(additional)
    if not raw or rebuilt != trace or row["attempts"] != [{"raw": raw}]:
        raise ValueError("分步回答与结算输入不符")
    decoded = json.loads(view.decode(raw))
    if row["result"] != [decoded["pick"], decoded.get("message", "")]:
        raise ValueError("分步回答与实际行动不符")
    return decoded, prompts


def _living_person(w, member):
    if type(member) is not int or not 0 <= member < len(w["people"]):
        raise ValueError("社交对象编号不存在")
    person = w["people"][member]
    if person["id"] != member or not person["alive"]:
        raise ValueError("社交参与者已淘汰或编号不符")


def _verify_expression(w, choice, answer, receipt, outgoing):
    names = social30.recipients(answer)
    body = answer["message"]
    if (
        not names
        or receipt.get("对象") != names[0]
        or receipt.get("收件人") != names
        or receipt.get("表达") != body
        or receipt.get("结果") != "已送达"
        or receipt.get("通信") != "已送达"
    ):
        raise ValueError("社交表达与收件人回执不符")
    delivered = []
    for event in outgoing:
        if (
            event["kind"] != "message"
            or event.get("action") != "mail"
            or event.get("text") != body
            or event["peer"] == choice["actor"]
        ):
            raise ValueError("社交表达投递对象或内容不符")
        delivered.append(social30.label(w["people"][event["peer"]]))
    if sorted(delivered) != sorted(names):
        raise ValueError("社交表达投递数量或收件人与授权不符")


def verify_day(w, log):
    day = w["day"]
    simple = w.get("cfg", {}).get("simple38")
    events = defaultdict(list)
    choices = {}
    for event in w["evidence"]:
        if simple and event["kind"] in ("message", "returned", "meeting"):
            _living_person(w, event["actor"])
            _living_person(w, event["peer"])
        if event["kind"] in ("message", "returned"):
            events[event["actor"]].append(event)
        if event["kind"] == "choice" and event["slot"] == "social":
            if simple:
                _living_person(w, event["actor"])
                if event["actor"] in choices:
                    raise ValueError("社交窗口重复")
            choices[event["actor"]] = event
    if simple:
        if events.keys() - choices.keys():
            raise ValueError("没有授权的投递")
        expected_keys = {f"{w['seed']}/{day}/{actor}/social" for actor in choices}
        if expected_keys != {key for key in log if key.endswith("/social")}:
            raise ValueError("社交窗口与授权记录不符")
    for key, row in log.items():
        if not key.endswith("/social"):
            continue
        actor = int(key.split("/")[-2])
        choice = choices[actor]
        if (
            simple
            and json.loads(row["messages"][1]["content"]).get("简化社交") is not True
        ):
            raise ValueError("社交提示与世界规则不符")
        answer, _ = replay(row)
        pick, body = answer["pick"], answer.get("message", "")
        extras = {
            k: v
            for k, v in answer.items()
            if k not in ("pick", "message", "reflection")
        }
        if choice["pick"] != pick or choice["extras"] != extras:
            raise ValueError("社交执行字段与回答不符")
        peer = identity32.verify_peer(w, choice, row, answer)
        outgoing = events[actor]
        direct = pick in social30.DIRECT
        if simple:
            social30.validate(answer)
            receipt = row.get("receipt")
            if not receipt or choice.get("通信") != receipt.get("通信"):
                raise ValueError("社交投递状态与回执不符")
            if any(
                receipt.get(k) != v for k, v in choice.get("directReceipt", {}).items()
            ):
                raise ValueError("定向行动回执与实际选择不符")
            if peer is not None:
                _living_person(w, peer)
            if pick != "mail" and body:
                raise ValueError("只有社交表达可以发送标签")
            if not choice.get("withdrawn") and pick == "mail":
                _verify_expression(w, choice, answer, receipt, outgoing)
                continue
        if choice.get("withdrawn") or not (direct or body):
            if outgoing:
                raise ValueError("没有授权的投递")
            if (
                pick.startswith(("accept:", "buy:"))
                and not choice.get("withdrawn")
                and row["receipt"].get("项目") != pick.split(":", 1)[1]
            ):
                raise ValueError("实际项目与所选项目不符")
            continue
        if direct:
            peer = int(answer["to"].rsplit("#", 1)[1])
            if simple:
                _living_person(w, peer)
                if peer == actor:
                    raise ValueError("不得向本人投递")
            if (
                social30.label(w["people"][peer]) != answer["to"]
                or row["receipt"].get("对象") != answer["to"]
            ):
                raise ValueError("收件人身份与回执不符")
        if len(outgoing) != 1 or outgoing[0]["peer"] != peer:
            raise ValueError("投递数量或对象与回答不符")
        delivery = outgoing[0]
        sent = delivery["kind"] == "message"
        if sent and (delivery["action"] != pick or delivery["text"] != body):
            raise ValueError("送达内容与回答不符")
        if sent != (row["receipt"].get("通信") == "已送达"):
            raise ValueError("投递结果与回执不符")
        if pick.startswith("pledge"):
            due = [
                p
                for p in w.get("pledges30", [])
                if p["actor"] == actor and p["due"] == day + 1
            ]
            expected = (
                [{"actor": actor, "peer": peer, "action": pick, "due": day + 1}]
                if sent
                else []
            )
            if due != expected:
                raise ValueError("承诺登记与投递不符")
        if pick in social30.PROJECTS:
            item = w.get("projects30", {}).get(f"{day}-{actor}")
            if bool(item) != sent or (
                sent
                and (
                    item["team"] != [actor, peer]
                    or item["title"] != social30.PROJECTS[pick]
                    or item["status"] != "邀请"
                )
            ):
                raise ValueError("合作登记与投递不符")
