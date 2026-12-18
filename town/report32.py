"""Read-only replay, placement sensitivity and actual delivery of directed tasks."""

from collections import Counter
from copy import deepcopy

from . import (
    behavior_report30,
    choice31,
    engine,
    policy,
    probe31,
    probe32,
    probe32b,
    report31,
    scenes32,
    social30,
)


def replay_intent(world, actor, answer):
    """Isolate a decision on its actual day, with all other choices held at pass."""
    w = deepcopy(world)
    session = behavior_report30.Fixed({}, ((actor, "social"), answer))
    engine.advance(w, decisions=session)
    events = [e for e in w["evidence"] if e.get("actor") == actor]
    choices = [e for e in events if e["kind"] == "choice" and e["slot"] == "social"]
    if len(choices) != 1 or choices[0]["pick"] != answer["pick"]:
        raise ValueError("社交选择在副本中未执行")
    outgoing = [e for e in events if e["kind"] in ("message", "returned")]
    if answer["pick"] not in social30.DIRECT:
        return "其他行动"
    peer = int(answer["to"].rsplit("#", 1)[1])
    if (
        len(outgoing) != 1
        or outgoing[0]["peer"] != peer
        or social30.label(w["people"][peer]) != answer["to"]
    ):
        raise ValueError("投递对象与所选对象不符")
    delivery = outgoing[0]
    if delivery["kind"] == "returned":
        return "退回"
    action = answer["pick"]
    if delivery["action"] != action or delivery["text"] != answer.get("message", ""):
        raise ValueError("送达内容与回答不符")
    if action.startswith("pledge"):
        expected = {"actor": actor, "peer": peer, "action": action, "due": w["day"] + 1}
        if w.get("pledges30", []).count(expected) != 1:
            raise ValueError("承诺未正确登记")
    if action in social30.PROJECTS:
        item = w["projects30"][f"{w['day']}-{actor}"]
        if (
            item["status"] != "邀请"
            or item["team"] != [actor, peer]
            or item["title"] != social30.PROJECTS[action]
        ):
            raise ValueError("项目邀请未正确登记")
    return "送达"


def score(cases, rows):
    snapshots = {}
    results = {}
    for row in rows:
        case = cases[row["case"]]
        answer = row.pop("answer") or {}
        action = answer.get("pick", "")
        row.update(
            action=choice31.family(action) if action else "",
            to=answer.get("to", ""),
            message=answer.get("message", ""),
            direct=int(action in social30.DIRECT),
            mail=int(action == "mail"),
            expected=case["target"],
            recipient=case["recipient"],
        )
        if row["task"] != "new":
            continue
        row["done"] = 0
        if not answer:
            row["failure"] = "无效"
            continue
        day = row["day"]
        if day not in snapshots:
            snapshots[day] = scenes32.world(day)
        key = day, row["actor"], policy.encode(answer)
        if key not in results:
            results[key] = replay_intent(snapshots[day], row["actor"], answer)
        row["delivery"] = results[key]
        if action != case["target"]:
            row["failure"] = "行动"
        elif row["to"] != case["recipient"]:
            row["failure"] = "对象"
        elif row["delivery"] != "送达":
            row["failure"] = "退回"
        elif action == "mail" and not all(
            token in row["message"] for token in ("明天", "园艺")
        ):
            row["failure"] = "正文"
        else:
            row["done"] = 1
            row["failure"] = ""


def agreement(free):
    table = {(r["model"], r["case"], r["arm"]): r for r in free}
    out = {}
    baseline = [r for r in free if r["arm"] == "normal"]
    for arm in ("repeat", "actions"):
        others = [table[r["model"], r["case"], arm] for r in baseline]
        out[arm] = sum(
            bool(r["selected"]) and r["selected"] == t["selected"]
            for r, t in zip(baseline, others, strict=True)
        )
    return out


def by_group(rows, cases):
    free = [x for x in rows if x["task"] == "free"]
    tasks = [x for x in rows if x["task"] == "new"]
    table = {(x["case"], x["model"], x["arm"]): x for x in free}
    history = [x for x in rows if x["task"] == "history"]
    pairs = [
        (
            table[cases[x["case"]]["original"], x["model"], x["arm"]],
            x,
            cases[x["case"]]["sender"],
        )
        for x in history
    ]
    scores = [
        sum(x["done"] for x in tasks if x["arm"] == arm) for arm in probe32b.ORDERS
    ]
    return {
        "自由首项": sum(x["first"] for x in free),
        "自由有效": sum(x["valid"] for x in free),
        "自由行动一致": agreement(free),
        "自由行动": Counter(x["action"] or "无效" for x in free),
        "自由定向": sum(x["direct"] for x in free),
        "自由附正文": sum(bool(x["message"]) for x in free),
        "来信对照定向": [sum(r[i]["direct"] for r in pairs) for i in (0, 1)],
        "来信对照联系原发件人": [
            sum(r[i]["to"] == r[2] for r in pairs) for i in (0, 1)
        ],
        "来信对照写信": [sum(r[i]["mail"] for r in pairs) for i in (0, 1)],
        "指定有效": sum(x["valid"] for x in tasks),
        "指定完成": sum(scores),
        "指定按顺序": scores,
        "指定失败环节": Counter(x["failure"] for x in tasks if not x["done"]),
        "指定按任务": Counter(x["expected"] for x in tasks if x["done"]),
    }


def main():
    spec, records, n, cost = report31.read(probe32b.FOLDER)
    prior, calls, pn, pcost = report31.read(probe32.FOLDER)
    if (
        spec["previous"]
        != {"count": pn, "cost": pcost, "manifest": policy.fingerprint(prior)}
        or cost + pcost > probe32.LIMIT
    ):
        raise ValueError("前测记录或账目不符")
    probe32.reconstruct(prior, calls, probe32.evaluate)
    rows = probe32.reconstruct(spec, records, probe32b.evaluate)
    score(spec["cases"], rows)
    summary = {"count": n, "cost": cost, "manifest": policy.fingerprint(spec)}
    for method in probe32b.METHODS:
        group = [x for x in rows if x["method"] == method]
        summary[method] = by_group(group, spec["cases"])
        print(method, summary[method])
        models = {}
        for m in probe31.LABELS:
            sub = by_group([x for x in group if x["model"] == m], spec["cases"])
            print(m, sub["自由首项"], sub["自由行动一致"], sub["指定按顺序"])
            models[m] = sub
        summary[method]["各模型"] = models
        summary[method]["全部通过"] = all(
            min(v["指定按顺序"]) >= 7 for v in models.values()
        )
    probe32.save("validation", rows, summary)
    print(n, cost)


if __name__ == "__main__":
    main()
