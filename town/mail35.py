"""Offline correspondence audit. Presentation and later contact are observable, intent is not."""

import json
from collections import defaultdict

from . import (
    choice31,
    decision31,
    identity32,
    label32,
    neutral32,
    policy,
    roles34,
    social30,
)


def _mailbox(person):
    # Copy the lists. No saved row is modified, including the archived last page.
    return {
        name: list(person.get(name, []))
        for name in ("unread30", "mail30", "received30", "sent30")
    }


def _read(box):
    """Reconstruct FIFO page boundaries independently of the engine's inbox."""
    queue = box["unread30"]
    if not queue:
        return box["mail30"], []
    page, fragments = [], []
    room = 1400
    while queue and room and len(page) < 4:
        day, sender, title, body = queue.pop(0)
        text, tail = body[:room], body[room:]
        room -= len(text)
        fragments.append((len(text), bool(tail)))
        if tail:
            continuation = title.removesuffix("（续）") + "（续）"
            queue.insert(0, [day, sender, continuation, tail])
            text += "…（后续下次显示）"
        page.append([day, sender, title, text])
    box["mail30"] = page
    box["received30"] = (
        box["received30"]
        + [policy.fingerprint(text.strip()) for _, _, _, text in page if text]
    )[-12:]
    return page, fragments


def _replay(world, choice, row, box, page, *, new_page=False):
    """Check actual action/target prompts via their recorded hashes, excluding confirmations."""
    answer, prompts = decision31.replay(row)
    config = world.get("cfg", {})
    simple = config.get("simple38")
    actor = choice["actor"]
    obs = json.loads(row["messages"][1]["content"])
    expected = {
        "本人": social30.label(world["people"][actor]),
        "来信": page,
        "本人最近发出": box["sent30"],
        "待履约": [],
        "未读信件或续页数": len(box["unread30"]),
    }
    if (simple or config.get("dialogue37")) and not new_page:
        expected["上次已读来信"] = [entry[:3] for entry in page]
        expected["来信"] = []
    roles34.clarify(expected)
    del expected["待履约"]
    if obs["日"] != world["day"] or obs["分钟"] != choice["time"]:
        raise ValueError("观察窗口不符")
    steps = row["phases31"]
    first_action = next(
        (i for i, s in enumerate(steps) if s["phase"] == "action"), None
    )
    if simple and (
        first_action is None
        or first_action >= len(prompts)
        or any(not s["phase"].startswith("reply") for s in steps[:first_action])
    ):
        raise ValueError("缺少首次社交行动提示")
    # A failed action still showed the inbox, but never opened a target prompt.
    family = None
    if not simple and row.get("socialMiss36") != "action":
        menu = choice31.build(row["messages"], row["mapping"])
        selected = next(
            step for step in steps if step["phase"] == "action" and "error" not in step
        )
        raw = label32.normalize(menu, selected["raw"], effects=neutral32.EFFECTS)
        family, _ = choice31.action_result(menu, raw)
    for field, value in expected.items():
        if obs.get(field) != value:
            raise ValueError(f"观察与重建的{field}不符")
        line = "\n" + field + " " + policy.encode(value) + "\n"
        if simple:
            # The compact target menu does not repeat the inbox.
            if field in ("来信", "上次已读来信") and line not in (
                "\n" + prompts[first_action][1]["content"] + "\n"
            ):
                raise ValueError(f"首次社交提示缺失{field}")
            continue
        for step, prompt in zip(steps, prompts[: len(steps)], strict=True):
            # A third in-person target attempt deliberately removes historical
            # names. The original action and first two attempts must still show them.
            if (
                step["phase"] == "target"
                and step["attempt"] >= 3
                and family in identity32.OFFLINE
                and field != "本人"
            ):
                if "\n" + field + " " in "\n" + prompt[1]["content"]:
                    raise ValueError(f"现场重选仍带有{field}")
                continue
            if line not in "\n" + prompt[1]["content"] + "\n":
                raise ValueError(f"实际分步提示缺失{field}")
    pick = answer["pick"]
    if row["status"] != "valid" or pick != choice["pick"]:
        raise ValueError("执行行动与模型决定不符")
    if choice.get("withdrawn"):
        return []
    text = answer.get("message", "")
    if simple and pick == "mail":
        names = social30.recipients(answer)
        receipt = row["receipt"]
        if (
            not names
            or not text
            or names != social30.recipients(choice["extras"])
            or names != receipt.get("收件人")
            or names[0] != receipt.get("对象")
            or text != receipt.get("表达")
            or receipt.get("结果") != "已送达"
        ):
            raise ValueError("社交表达与收件人回执不符")
        outgoing = []
        for name in names:
            peer = int(name.rsplit("#", 1)[1])
            if (
                peer == actor
                or not 0 <= peer < len(world["people"])
                or social30.label(world["people"][peer]) != name
            ):
                raise ValueError("收件人身份不符")
            outgoing.append((peer, pick, text))
        return outgoing
    if pick in social30.DIRECT:
        peer = int(answer["to"].rsplit("#", 1)[1])
        if (
            social30.label(world["people"][peer]) != answer["to"]
            or choice["extras"].get("to") != answer["to"]
            or row["receipt"].get("对象") != answer["to"]
        ):
            raise ValueError("收件人身份不符")
    elif text:
        peer = identity32.verify_peer(world, choice, row, answer)
    else:
        return []
    return [(peer, pick, text)]


def _summarize(letters, errors, windows):
    sent = [item for item in letters if item["status"] == "sent"]
    by_pair = defaultdict(list)
    for item in sent:
        by_pair[item["actor"], item["peer"]].append(item)
    reverse = set()
    with_text = both_text = 0
    for item in sent:
        item["recipientWindows"] = sum(
            stamp > (item["day"], item["minute"]) for stamp in windows[item["peer"]]
        )
        first = item["firstShown"]
        if first is None:
            continue
        # All incoming pages are shown before this window's outgoing messages.
        later = [
            other
            for other in by_pair[item["peer"], item["actor"]]
            if [other["day"], other["minute"]] >= first
        ]
        item["reverse"] = [other["id"] for other in later]
        reverse.update(item["reverse"])
        if any(other["text"].strip() for other in later):
            with_text += 1
            both_text += bool(item["text"].strip())
    shown = sum(item["firstShown"] is not None for item in sent)
    full = sum(item["fullyShown"] is not None for item in sent)
    return {
        "sent": len(sent),
        "returned": len(letters) - len(sent),
        "withText": sum(bool(item["text"].strip()) for item in sent),
        "queued": sum(item["queued"] for item in sent),
        "firstShown": shown,
        "fullyShown": full,
        "partiallyShown": shown - full,
        "notShown": len(sent) - shown,
        "noLaterWindow": sum(not item["recipientWindows"] for item in sent),
        "pages": sum(len(item["pages"]) for item in sent),
        "continuations": sum(
            page["continuation"] for item in sent for page in item["pages"]
        ),
        "repeats": sum(len(item["repeats"]) for item in sent),
        "reverseAfterShown": sum(bool(item["reverse"]) for item in sent),
        "reverseWithText": with_text,
        "withTextBothWays": both_text,
        "distinctReverse": len(reverse),
        "errors": len(errors),
    }


def trace(start, days):
    """Trace new dispatches only. Existing 0.30 queue entries still consume page space."""
    boxes = {p["id"]: _mailbox(p) for p in start["people"]}
    letters, errors = [], []
    windows = defaultdict(list)
    # A resident has at most one social decision per day, even across windows.
    by_sender = {}
    previous = start["day"]
    for world, log in days:
        day = world["day"]
        people = world["people"]
        simple = world.get("cfg", {}).get("simple38")

        def issue(detail, actor=None, minute=None, *, day=day):
            errors.append(
                {"day": day, "minute": minute, "actor": actor, "detail": detail}
            )

        if day != previous + 1 or world["seed"] != start["seed"]:
            issue("世界或日期不连续")
        previous = day
        for person in people:
            if person["id"] not in boxes:
                boxes[person["id"]] = _mailbox({})
        choices = {}
        deliveries = defaultdict(list)
        for event in world["evidence"]:
            if event["kind"] == "choice" and event["slot"] == "social":
                actor = event["actor"]
                if actor in choices:
                    issue("重复社交窗口", actor, event["time"])
                choices[actor] = event
            elif event["kind"] in ("message", "returned"):
                deliveries[event["actor"]].append(event)
        rows = {
            int(key.split("/")[-2]): row
            for key, row in log.items()
            if key.endswith("/social")
        }
        for actor in (rows.keys() ^ choices.keys()) | (
            deliveries.keys() - choices.keys()
        ):
            issue("社交日志、选择或寄出事件缺少对应窗口", actor)

        for minute in sorted({choice["time"] for choice in choices.values()}):
            outgoing = {}
            for actor, choice in choices.items():
                if choice["time"] != minute:
                    continue
                windows[actor].append((day, minute))
                box = boxes[actor]
                page, fragments = _read(box)
                try:
                    outgoing[actor] = _replay(
                        world, choice, rows[actor], box, page, new_page=bool(fragments)
                    )
                except (ValueError, KeyError, IndexError, TypeError) as exc:
                    issue(f"社交回放不符，{exc}", actor, minute)
                    outgoing[actor] = []
                    continue
                for index, (sent_day, sender, title, _) in enumerate(page):
                    item = by_sender.get((sent_day, sender, actor))
                    if item is None:  # A page from before the observation period.
                        continue
                    if not fragments:
                        item["repeats"].append([day, minute])
                        continue
                    count, more = fragments[index]
                    item["queued"] = True
                    if item["firstShown"] is None:
                        item["firstShown"] = [day, minute]
                    item["pages"].append(
                        {
                            "day": day,
                            "minute": minute,
                            "characters": count,
                            "continuation": title.endswith("（续）"),
                            "more": more,
                        }
                    )
                    if not more and sum(p["characters"] for p in item["pages"]) == len(
                        item["text"]
                    ):
                        item["fullyShown"] = [day, minute]

            # The engine dispatches in proposal order, after all readers have acted.
            if [i for i in deliveries if i in outgoing] != [
                i for i in outgoing if deliveries.get(i)
            ]:
                issue("同窗投递次序与提议次序不符", minute=minute)
            for actor, authorized in outgoing.items():
                events = deliveries.get(actor, [])
                if len(events) != len(authorized):
                    issue("寄出次数与授权不符", actor, minute)
                for number, event in enumerate(events):
                    expected = authorized[number] if number < len(authorized) else None
                    peer = event.get("peer")
                    returned = event["kind"] == "returned"
                    if returned:
                        pick = choices[actor]["pick"]
                        text = expected[2] if expected else ""
                    else:
                        pick = event.get("action")
                        text = event.get("text")
                        if not isinstance(pick, str) or not isinstance(text, str):
                            issue("寄出记录缺少行动或原文", actor, minute)
                            continue
                    if expected != (peer, pick, text):
                        issue("寄出对象、行动或正文与授权不符", actor, minute)
                    reason = event.get("reason", "")
                    result = "退回，" + reason if returned else "已送达"
                    receipt = rows.get(actor, {}).get("receipt", {})
                    if (
                        choices[actor].get("通信") != result
                        or receipt.get("通信") != result
                    ):
                        issue("寄出结果与回执不符", actor, minute)
                    item = {
                        "id": f"{day}/{minute}/{actor}/{number}",
                        "day": day,
                        "minute": minute,
                        "actor": actor,
                        "peer": peer,
                        "action": pick,
                        "text": text,
                        "status": "returned" if returned else "sent",
                        "reason": reason,
                        "queued": False,
                        "recipientWindows": 0,
                        "firstShown": None,
                        "fullyShown": None,
                        "pages": [],
                        "repeats": [],
                        "reverse": [],
                    }
                    letters.append(item)
                    if returned:
                        continue
                    if peer not in boxes:
                        issue("收件人不存在", actor, minute)
                        continue
                    sender = social30.label(people[actor])
                    by_sender[day, sender, peer] = item
                    title = (
                        social30.SIMPLE_MAIL
                        if simple and pick == "mail"
                        else social30.DIRECT.get(pick, "邀约附信")
                    )
                    boxes[peer]["unread30"].append([day, sender, title, text])
                    summary = text if len(text) <= 160 else text[:160] + "…（摘要）"
                    if simple or world.get("cfg", {}).get("dialogue37"):
                        summary = "已送达"
                    entry = [day, social30.label(people[peer]), title, summary]
                    box = boxes[actor]
                    box["sent30"] = (box["sent30"] + [entry])[-2:]

        for person in people:
            actor = person["id"]
            box = boxes[actor]
            for field, value in box.items():
                if value != person.get(field, []):
                    issue(f"日末 {field} 与逐窗重建不符", actor)
            if box["unread30"] == person.get("unread30", []):
                for sent_day, sender, _, _ in box["unread30"]:
                    item = by_sender.get((sent_day, sender, actor))
                    if item is not None:
                        item["queued"] = True

    return {
        "summary": _summarize(letters, errors, windows),
        "letters": letters,
        "errors": errors,
    }
