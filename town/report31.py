"""Read-only reconstruction of each probe and each target/ordering contrast."""

import csv
import json
import sqlite3
from contextlib import closing
from copy import deepcopy

from . import (
    behavior30,
    behavior_report30,
    choice31,
    engine,
    launch29,
    plain31,
    policy,
    probe31,
    routes16,
    server,
    social30,
)

OUT = probe31.ROOT / "output/probe31"


def read(folder=probe31.FOLDER):
    with closing(
        sqlite3.connect((folder / "study.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as db:
        spec = json.loads(db.execute("SELECT spec FROM meta").fetchone()[0])
        if spec != launch29.read(folder / "manifest.json"):
            raise ValueError("诊断登记不一致")
        records = {}
        cost = 0
        n = 0
        for k, route, digest, reply, fee in db.execute(
            "select k,model,digest,reply,fee from calls order by rowid"
        ):
            if reply is None or fee is None:
                raise ValueError("诊断尚未完成")
            result = server.unpack(reply)
            n += 1
            cost += fee
            if not result.get("error"):
                key = k.split("/net/")[0]
                if key in records:
                    raise ValueError("同一请求有多份有效回复")
                records[key] = (route, digest, result)
    return spec, records, n, round(cost, 10)


def reconstruct(spec, records):
    seen = set()
    rows = []
    for job in spec["jobs"]:
        model, i, method, arm = job
        case = spec["cases"][i]
        route = dict(spec["routes"][spec["labels"].index(model)], max_tokens=None)
        sent = {}

        def fetch(key, messages, route=route, sent=sent):
            name, digest, call = records[key]
            if name != route["model"] or digest != policy.fingerprint(
                routes16.payload(route, messages)
            ):
                raise ValueError("请求重建失败 " + key)
            sent[key.split("/")[-1]] = messages
            seen.add(key)
            return (
                None
                if call.get("finish") == "length" or call.get("refusal")
                else call.get("raw")
            )

        answer, trace = probe31.evaluate(case, job, fetch)
        pick = answer["pick"] if answer else ""
        action = choice31.family(pick) if pick else ""
        menu = choice31.build(case["messages"], case["mapping"])
        attempted = action
        first = False
        if method == "one":
            offered = json.loads(sent["one"][1]["content"])["选项"]
            try:
                code = choice31.parse(trace[0]["raw"])["pick"]
                first = code == offered[0]["编号"]
                attempted = choice31.family(case["mapping"][code])
            except (ValueError, KeyError, TypeError):
                attempted = ""
        else:
            try:
                attempted, _ = choice31.action_result(menu, trace[0]["raw"])
                offered = (
                    plain31.items(menu, arm == "actions")
                    if method == "plain"
                    else json.loads(sent["action"][1]["content"])["可选行动"]
                )
                first = menu["titles"][attempted] == offered[0]["行动"]
            except ValueError:
                attempted = ""
        target = case["target"]
        row = {
            "model": model,
            "case": i,
            "actor": case["person"],
            "task": case["task"],
            "method": method,
            "arm": arm,
            "first": int(first),
            "selected": attempted,
            "pick": pick,
            "to": answer.get("to", "") if answer else "",
            "action": action,
            "valid": int(answer is not None),
            "expected": target,
            "recipient": case["recipient"],
            "actionOK": int(attempted == choice31.family(target)) if target else "",
            "done": 0 if target else "",
            "reason": trace[-1].get("error", ""),
            "cancelled": int(
                bool(attempted and attempted != "pass" and pick == "pass")
            ),
            "message": answer.get("message", "") if answer else "",
            "answer": answer,
        }
        rows.append(row)
    if seen != records.keys():
        raise ValueError("存在未核对请求")
    return rows


def settle(spec, rows):
    # One real action per independent copy. No other decision or formal world changes.
    with closing(behavior30.source()) as db:
        start, _ = behavior_report30.history(db, 86)
    cache = {}
    for row in rows:
        answer = row.pop("answer")
        case = spec["cases"][row["case"]]
        if not answer or not case["target"]:
            continue
        signature = (row["actor"], policy.encode(answer))
        if signature not in cache:
            world = deepcopy(start)
            world["cfg"].update(behavior_report30.launch30.SETTINGS)
            world["projects30"] = {
                f"85-{j}": {
                    "team": [4, j],
                    "title": "短片放映",
                    "status": "邀请",
                    "day": 85,
                    "until": 88,
                }
                for j in range(30)
                if j != 4
            }
            session = behavior_report30.Fixed({}, ((row["actor"], "social"), answer))
            engine.advance(world, decisions=session)
            cache[signature] = (
                [
                    e
                    for e in world["evidence"]
                    if e.get("actor") == row["actor"]
                    and e["kind"] in ("message", "returned", "choice")
                    and e.get("slot", "social") == "social"
                ],
                world.get("pledges30", []),
                world["projects30"],
                [
                    i
                    for i, _, amount, label in world["ledger"]
                    if label == "合作场地费" and amount == 1
                ],
            )
        events, pledges, projects, investors = cache[signature]
        choices = [e for e in events if e["kind"] == "choice"]
        if len(choices) != 1 or choices[0]["pick"] != answer["pick"]:
            raise ValueError("行动未重现")
        deliveries = [e for e in events if e["kind"] == "message"]
        row["delivery"] = choices[0].get("通信", "")
        if deliveries:
            row["actualPeer"] = deliveries[0]["peer"]
        if answer["pick"] != case["target"]:
            continue
        actor = row["actor"]
        peer = int(case["recipient"].rsplit("#", 1)[1])
        key = case["target"]
        if key.startswith("accept:"):
            item = projects[key.split(":", 1)[1]]
            ok = (
                item["team"] == [peer, actor]
                and item["status"] == "在售"
                and sorted(investors) == sorted([actor, peer])
            )
        else:
            ok = bool(
                deliveries
                and deliveries[0]["peer"] == peer
                and deliveries[0]["action"] == key
                and deliveries[0]["text"] == answer.get("message", "")
            )
            if key.startswith("pledge"):
                ok = (
                    ok
                    and {"actor": actor, "peer": peer, "action": key, "due": 87}
                    in pledges
                )
            if key in social30.PROJECTS:
                item = projects.get(f"86-{actor}", {})
                ok = (
                    ok
                    and item.get("team") == [actor, peer]
                    and item["title"] == social30.PROJECTS[key]
                )
            if key == "mail":
                ok = ok and "园艺" in answer["message"] and "明天" in answer["message"]
        row["done"] = int(ok)


def stats(rows):
    table = {(x["model"], x["case"], x["method"], x["arm"]): x for x in rows}
    summary = {}
    for method in dict.fromkeys(row["method"] for row in rows):
        result = {}
        for arm in probe31.ARMS + (("targetRepeat",) if method != "one" else ()):
            group = [x for x in rows if x["arm"] == arm and x["method"] == method]
            scored = [x for x in group if x["task"] != "free"]
            result[arm] = {
                "指定可执行": sum(x["valid"] for x in scored),
                "自由可执行": sum(x["valid"] for x in group if x["task"] == "free"),
                "主动撤回": sum(x["cancelled"] for x in scored),
                "有效": sum(x["valid"] for x in group),
                "行动符合": sum(x["actionOK"] for x in scored),
                "完成": sum(x["done"] for x in scored),
                "各模型": [
                    sum(x["done"] for x in scored if x["model"] == name)
                    for name in probe31.LABELS
                ],
                "首项": [
                    sum(x["first"] for x in scored if x["model"] == name)
                    for name in probe31.LABELS
                ],
                "原题与新增": [
                    sum(x["done"] for x in scored if x["task"] == k)
                    for k in ("known", "new")
                ],
                "自由题选择定向": [
                    sum(
                        x["pick"] in social30.DIRECT
                        for x in group
                        if x["task"] == "free" and x["model"] == name
                    )
                    for name in probe31.LABELS
                ],
            }
        for arm in ["repeat", "actions"]:
            pairs = [
                (table[m, i, method, "normal"], table[m, i, method, arm])
                for m in probe31.LABELS
                for i in range(8)
            ]
            result[arm]["行动一致"] = sum(
                bool(x["selected"]) and x["selected"] == y["selected"] for x, y in pairs
            )
        if method != "one":
            trio = [
                [
                    table[m, i, method, arm]
                    for arm in ("normal", "targetRepeat", "targets")
                ]
                for m in probe31.LABELS
                for i in range(8)
            ]
            trio = [group for group in trio if group[0]["selected"] in social30.DIRECT]
            result["定向行动固定"] = {
                "组数": len(trio),
                "对象均有效": sum(all(r["to"] for r in group) for group in trio),
                "同序同人": sum(
                    bool(a["to"]) and a["to"] == b["to"] for a, b, c in trio
                ),
                "倒序同人": sum(
                    bool(a["to"]) and a["to"] == c["to"] for a, b, c in trio
                ),
            }
        result["达标"] = all(
            n >= 7
            for arm in ("normal", "repeat", "actions", "targets")
            for n in result[arm]["各模型"]
        )
        summary[method] = result
    return summary


def main():
    spec, records, n, cost = read()
    rows = reconstruct(spec, records)
    followup, replies, count, fee = read(probe31.ROOT / "runs/probe31b")
    if (
        followup["prior"]
        != {"fee": cost, "calls": n, "manifest": policy.fingerprint(spec)}
        or followup["cases"] != spec["cases"]
        or followup["routes"] != spec["routes"]
        or cost + fee > probe31.LIMIT
    ):
        raise ValueError("补测账目或场景不一致")
    rows.extend(reconstruct(followup, replies))
    settle(spec, rows)
    summary = stats(rows)
    OUT.mkdir(exist_ok=True)
    with (OUT / "results.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, list(dict.fromkeys(k for row in rows for k in row)))
        writer.writeheader()
        writer.writerows(rows)
    receipts = {}
    for stage, data, calls, billed, results in [
        (spec["stage"], spec, n, cost, records),
        (followup["stage"], followup, count, fee, replies),
    ]:
        receipts[stage] = {
            "count": calls,
            "cost": billed,
            "manifest": policy.fingerprint(data),
            "length": [
                k
                for k, (_, _, call) in results.items()
                if call.get("finish") == "length"
            ],
        }
    summary.update(calls=n + count, fee=round(cost + fee, 10), receipts=receipts)
    text = json.dumps(summary, ensure_ascii=False, indent=2)
    (OUT / "summary.json").write_bytes(text.encode())
    print(summary["calls"], summary["fee"])
    for method in (*probe31.PROTOCOLS, "plain"):
        print(method, summary[method])


if __name__ == "__main__":
    main()
