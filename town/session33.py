"""Require an explicit decision on consequential drafts before the batch settles."""

import json
from collections import Counter

from . import (
    choice31,
    cognition17,
    confirm33,
    decision31,
    limited34,
    policy,
    roles34,
    scope34,
    social30,
)


def summary(record):
    checks = [
        {"行动": item["terms"]["行动"], "决定": item["decision"]}
        for item in record["checks"]
    ]
    if "scope34" in record:
        scope = record["scope34"]
        checks[0].update(
            本人选择的角色=scope["selected"], 交易所需角色=scope["required"]
        )
    return checks


class Session(decision31.Session):
    typed_codes = True
    allow_format_miss = False

    def present(self, w, p, t, slot, choices, facts):
        view = super().present(w, p, t, slot, choices, facts)
        if slot == "social" and w["cfg"].get("social30"):
            obs = json.loads(view.messages[1]["content"])
            roles34.clarify(obs)
            view.messages[1]["content"] = policy.encode(obs)
        return view

    def request(self, route, messages, budget):
        draft = super().request(route, messages, budget)
        view, _, _ = self.context.validation
        key = self.context.key
        slot = key.rsplit("/", 1)[1]

        def send(field, number, prompt):
            return self.send(f"{key}/confirm/{field}/{number}", route, prompt)

        final, record = scope34.authorize(
            view,
            slot,
            draft,
            send,
            protocol=limited34,
            allow_format_miss=self.allow_format_miss,
        )
        self.context.validation_result["draftHash33"] = policy.fingerprint(draft)
        if record is not None:
            self.context.validation_result["confirmation33"] = record
        return final

    def close_day(self, w):
        for event in w["evidence"]:
            if event["kind"] != "choice" or event["source"] == "rule":
                continue
            key = f"{w['seed']}/{w['day']}/{event['actor']}/{event['slot']}"
            row = self.log[key]
            record = row.get("confirmation33")
            if record is not None:
                event["交易复核"] = summary(record)
            missed = confirm33.missed_fields(row)
            if missed:
                event["技术未执行"] = missed
        super().close_day(w)
        verify_day(w, self.log)

    def playback_context(self, key):
        result = super().playback_context(key)
        row = self.log[key]
        if "confirmation33" in row and not key.endswith("/social"):
            _, prompts = replay_order(row, key.rsplit("/", 1)[1])
            result["复核时所见"] = prompts
        return result


class ContinuingSession(Session):
    """Only isolated malformed replies can leave an item unexecuted."""

    allow_format_miss = True


def replay_order(row, slot):
    view = cognition17.Presentation(
        row["messages"],
        row["mapping"],
        row["budget"],
        policy.UNLIMITED if slot == "social" else None,
    )
    record = row.get("confirmation33")
    if "socialMiss36" in row:
        if slot != "social" or record is not None:
            raise ValueError("缺失社交行动或对象时不得出现交易")
        decision31.replay(row)
    draft = record["draft"] if record else row["attempts"][-1]["raw"]
    if policy.fingerprint(draft) != row.get("draftHash33"):
        raise ValueError("原始草稿缺失或已变化")
    final, prompts = scope34.replay(view, slot, draft, record, protocol=limited34)
    if row["attempts"] != [{"raw": final}]:
        raise ValueError("授权结果与结算输入不符")
    answer = json.loads(view.decode(final))
    if row["result"] != [answer["pick"], answer.get("message", "")]:
        raise ValueError("授权结果与最终选择不符")
    return answer, prompts


def verify_day(w, log):
    """Cross-check execution fields, receipts and outgoing payments in both directions."""
    from . import firm35

    firm35.verify(w, log)
    choices = {
        (e["actor"], e["slot"]): e for e in w["evidence"] if e["kind"] == "choice"
    }
    answers = {}
    for key, row in log.items():
        _, actor, slot = key.rsplit("/", 2)
        actor = int(actor)
        answer, _ = replay_order(row, slot)
        event = choices[actor, slot]
        missed = confirm33.missed_fields(row) or None
        if any(item.get("技术未执行") != missed for item in (event, row["receipt"])):
            raise ValueError("技术未执行记录与回执不一致")
        extras = {
            k: v
            for k, v in answer.items()
            if k not in ("pick", "message", "reflection")
        }
        if event["pick"] != answer["pick"] or event["extras"] != extras:
            raise ValueError("未经授权的执行字段")
        record = row.get("confirmation33")
        receipt = summary(record) if record else None
        if receipt != row["receipt"].get("交易复核") or receipt != event.get(
            "交易复核"
        ):
            raise ValueError("授权结果与日终回执不符")
        answers[actor, slot] = answer

    def require(actor, slot, field, value):
        answer = answers.get((actor, slot))
        if actor < w["initial"] and (answer is None or answer.get(field) != value):
            raise ValueError(f"{actor} 的 {slot} 出现未经确认的交易")

    for event in w["evidence"]:
        if event["kind"] == "mealAid":
            require(event["source"], "market", "aid", event["mode"])
    for pledge in w.get("pledges30", []):
        if pledge["due"] == w["day"] + 1:
            require(pledge["actor"], "social", "pick", pledge["action"])
    fees = Counter()
    for code, item in w.get("projects30", {}).items():
        if item["day"] != w["day"]:
            continue
        host, guest = item["team"]
        if item["status"] == "邀请":
            kind = next(
                k for k, title in social30.PROJECTS.items() if title == item["title"]
            )
            require(host, "social", "pick", kind)
        elif item["status"] == "在售":
            require(guest, "social", "pick", "accept:" + code)
            fees.update([host, guest])
    for payer, peer, amount, label in w["ledger"]:
        if label == "合作场地费":
            fees[payer] -= amount
        elif label == "合作分红":
            for actor in (payer, peer):
                require(actor, "work", "pool", "合作")
        elif label == "购置设备":
            require(payer, "work", "pick", "crew")
        elif label == "购入自住房":
            require(payer, "work", "housing", "购房")
        elif label == "社团共同活动":
            require(payer, "social", "pick", "vote")
        elif label in ("朋友互助", "项目分成") and payer < w["initial"]:
            if (payer, "social") not in answers:
                raise ValueError("无窗口却出现社交支出")
            pick = answers[payer, "social"]["pick"]
            expected = "give" if label == "朋友互助" else "buy"
            if choice31.family(pick) != expected:
                raise ValueError("未经确认的社交支出")
            if expected == "give":
                if w["cfg"].get("balance43"):
                    choice = next(
                        (
                            e
                            for e in w["evidence"]
                            if e["kind"] == "choice"
                            and e["slot"] == "social"
                            and e["actor"] == payer
                        ),
                        None,
                    )
                    target = (
                        choice["peers"][int(pick[4:])][0]
                        if choice and pick.startswith("give")
                        else None
                    )
                    if target != peer or amount != 5:
                        raise ValueError("赠款对象或金额不符")
                elif w["people"][payer]["meet"] != peer or amount != 5:
                    raise ValueError("赠款对象或金额不符")
    if any(fees.values()):
        raise ValueError("合作出资与已接受项目不符")
