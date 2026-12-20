"""Read only closed days, verify physical transmissions and count each choice once."""

import json
import sqlite3
from collections import Counter
from contextlib import closing

from .. import launch29, policy, routes16, server
from ..v45 import choice, layout
from .analysis import Positions, write_orders
from .balance import allocate
from .session import arrange


def verify_calls(db, route, row, order, decisions, stream, totals):
    key, model = row["key"], row["route"]
    trace = row["menu41"]
    if not trace["wire"] or len(trace["wire"]) != row["answerNumber"]:
        raise ValueError("缺少原始回答记录 " + key)
    for number, wire in enumerate(trace["wire"], 1):
        request = f"{key}/{number}"
        form = layout.question(key, row["messages"], number)
        obs = json.loads(form.messages[1]["content"])
        shown = arrange(obs, row["mapping"], form.leisure, order)
        choice.encode_observation(form.messages, obs)
        digest = policy.fingerprint(form.messages)
        record = db.execute(
            "SELECT model,messagesHash,presentation FROM positions48 WHERE k=?", (request,)
        ).fetchone()
        if (
            shown != trace["position48"]
            or digest != wire["messagesHash"]
            or record != (model, digest, policy.encode(shown))
        ):
            raise ValueError("题面、顺序或展示记录不一致 " + request)
        expected = policy.fingerprint(routes16.payload(route, form.messages))
        totals["answers"] += 1
        retry = 0
        while True:
            call_key = f"{request}/net/{retry}" if retry else request
            paid = db.execute(
                "SELECT model,digest,reply FROM calls WHERE k=?", (call_key,)
            ).fetchone()
            if not paid or paid[:2] != (model, expected) or paid[2] is None:
                raise ValueError("请求指纹或回执不符 " + call_key)
            call = server.unpack(paid[2])
            failed = bool(call.get("error"))
            totals["transmissions"] += 1
            totals["transportErrors"] += failed
            print(
                policy.encode(
                    {
                        "key": call_key,
                        "model": model,
                        "messagesHash": digest,
                        "transportError": failed,
                        "order": shown,
                        "choice": decisions
                        if not failed and number == len(trace["wire"])
                        else None,
                    }
                ),
                file=stream,
            )
            if not failed:
                raw = (
                    None
                    if call.get("finish") == "length" or call.get("refusal")
                    else call.get("raw")
                )
                if raw != wire["raw"]:
                    raise ValueError("模型回执与决策日志不一致 " + request)
                break
            retry += 1


def audit_day(db, rows, routes, counts, stream, totals, positions, baseline):
    def planning_order(row):
        _, _, actor, slot = row["key"].split("/")
        return slot != "work", int(actor)

    for row in sorted(rows.values(), key=planning_order):
        key, model = row["key"], row["route"]
        if not key.endswith(("/work", "/market")):
            continue
        obs = json.loads(row["messages"][1]["content"])
        menus = {}
        if key.endswith("/work"):
            menus["work"] = [row["mapping"][item["编号"]] for item in obs["选项"]]
        fields = obs["可选顶层字段及合法值"]
        if "leisure" in fields:
            menus["leisure"] = fields["leisure"]
        if row["status"] != "valid" or bool(row["menu41"]["codes"]) != ("leisure" in menus):
            raise ValueError("决策或菜单无效 " + key)
        if not menus:
            continue
        draft = row.get("confirmation33", {}).get("draft", row["attempts"][-1]["raw"])
        if policy.fingerprint(draft) != row["draftHash33"]:
            raise ValueError("复核前的选择已变化 " + key)
        answer = json.loads(draft)
        order = {}
        decisions = {}
        for kind, offered in menus.items():
            order[kind] = allocate(counts, key, model, kind, offered)
            if kind == "work":
                selected = row["mapping"][answer["pick"]]
                totals["workChangedAtConfirmation"] += selected != row["result"][0]
            else:
                selected = answer.get("leisure")
                totals["eveningLeisure"] += key.endswith("/market")
            baseline.add(model, kind, offered, None)
            positions.add(model, kind, order[kind], selected)
            decisions[kind] = {
                "item": selected,
                "rank": order[kind].index(selected) + 1 if selected is not None else None,
            }
            totals[kind] += 1
        totals["windows"] += 1
        verify_calls(db, routes[model], row, order, decisions, stream, totals)


def analyze(folder, output):
    folder = folder.resolve()
    spec = launch29.read(folder / "manifest.json")
    if not spec["decisionProtocol"].get("position48"):
        raise ValueError("旧协议没有逐次展示账本，不能按新版分析")
    routes = {route["model"]: route for route in spec["models"]}
    uri = (folder / "study.sqlite").as_uri() + "?mode=ro"
    result = {}
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("BEGIN")
        if json.loads(db.execute("SELECT spec FROM meta").fetchone()[0]) != spec:
            raise ValueError("数据库与登记版本不符")
        for arm, seed, last in db.execute(
            "SELECT id,seed,max(day) FROM decisions JOIN worlds USING(id) GROUP BY id,seed"
        ):
            if last == 0:
                continue
            directory = output / str(seed)
            directory.mkdir(exist_ok=True, parents=True)
            positions, baseline = Positions(), Positions()
            totals = Counter()
            counts = {}
            temporary = directory / "逐次顺序.jsonl.tmp"
            with temporary.open("w", encoding="utf8") as stream:
                days = db.execute(
                    "SELECT day,log FROM decisions WHERE id=? AND day>0 ORDER BY day", (arm,)
                )
                for day, blob in days:
                    totals["days"] += 1
                    if totals["days"] != day:
                        raise ValueError("缺少已结算日")
                    rows = server.unpack(blob)
                    if any(
                        key != row["key"]
                        or not key.startswith(f"{seed}/{day}/")
                        or row["route"] != spec["assignments"][str(seed)][int(key.split("/")[2])]
                        for key, row in rows.items()
                    ):
                        raise ValueError("世界、日期、居民或模型分配不符")
                    audit_day(db, rows, routes, counts, stream, totals, positions, baseline)
            recorded = sum(
                int(key.split("/")[1]) <= last
                for (key,) in db.execute("SELECT k FROM positions48 WHERE k LIKE ?", (f"{seed}/%",))
            )
            if totals["answers"] != recorded:
                raise ValueError("存在未核对的已结算日展示记录")
            temporary.replace(directory / "逐次顺序.jsonl")
            write_orders(directory)
            result[str(seed)] = {
                "audit": dict(totals),
                "sameMenusOriginalOrder": baseline.balance(),
                **positions.write(directory),
            }
    if not result:
        raise ValueError("尚无完整的决策日")
    return result
