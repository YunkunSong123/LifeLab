"""Use a temporary journal to replay the actual interrupted day, plus synthetic rate limits."""

import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from .. import (
    admit21,
    launch21,
    launch28,
    launch40,
    launch41,
    menu41,
    meter21,
    policy,
    probes21,
    proof39,
    replay35,
    routes16,
    server,
)
from ..v45.offline import inline_answer
from ..v48c.recovery import read_only
from ..v49b import checks as previous
from ..v49e import feather
from . import study, transport


def verify_surveys(scratch, calls, bounds, world, spec, recorded):
    scratch.execute("DELETE FROM calls")
    scratch.executemany("INSERT INTO calls VALUES(?,?,?,?,?)", calls)
    plan = admit21.plan21()
    plan["models"] = [
        dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in plan["models"]
    ]
    receipts = replay35.Receipts(scratch, plan, bounds, world["day"])
    routes = spec["assignments"][str(world["seed"])]
    answers = probes21.collect(world, routes, SimpleNamespace(map=map), receipts)
    if (
        server.unpack(server.pack(answers)) != recorded
        or receipts.calls.keys() != receipts.used
    ):
        raise ValueError("问卷重放或回执数量不符")
    return {
        "surveyCalls": len(receipts.used),
        "surveyNetworkRetries": receipts.retries,
        "surveyFee": round(receipts.fee, 10),
    }


def verify_day(folder, spec, day):
    """Rebuild the exact day, including request fingerprints, fees and surveys."""
    with read_only(folder) as db:
        db.execute("BEGIN")
        frames = db.execute(
            "SELECT model,log,surveys FROM frames JOIN decisions USING(id,day) "
            "WHERE id=1 AND day IN (?,?) ORDER BY day",
            (day - 1, day),
        ).fetchall()
        if len(frames) != 2:
            raise ValueError(f"第 {day} 天尚未结算")
        initial = server.unpack(frames[0][0])
        world, log, surveys = (server.unpack(blob) for blob in frames[1])
        calls = db.execute(
            "SELECT k,model,digest,fee,reply FROM calls WHERE k GLOB ?",
            (f"210801/{day}/*",),
        ).fetchall()
    with (
        study.runtime(spec, folder),
        transport.response_check(spec, 210801, day),
        closing(sqlite3.connect(":memory:")) as scratch,
    ):
        bounds = {
            "start": day - 1,
            "end": day,
            "seed": 210801,
            "cap": launch40.budget(spec),
        }
        scratch.execute("CREATE TABLE meta(id,spec)")
        scratch.execute("INSERT INTO meta VALUES(1,?)", (policy.encode(bounds),))
        scratch.execute("CREATE TABLE calls(k PRIMARY KEY,model,digest,fee,reply)")
        decisions = [row for row in calls if "/probe/" not in row[0]]
        probes = [row for row in calls if "/probe/" in row[0]]
        scratch.executemany("INSERT INTO calls VALUES(?,?,?,?,?)", decisions)
        result = replay35.check(scratch, [(world, log)], initial=initial)
        if not result["ok"] or result["worldReplays"] != [day]:
            raise ValueError(result["errors"][:3])
        proof39.verify_day(world, log, initial["invites39"])
        result.update(verify_surveys(scratch, probes, bounds, world, spec, surveys))
    return result


def rehearse(plan, spec, old):
    day = spec["continuation49f"]["closedDays"]["210801"] + 1
    prefix = f"210801/{day}/*"
    first = spec["continuation49f"]["firstDay"]["210801"]
    forced = []
    tested_models = set()

    def synthetic(route, body):
        if (
            route["max_tokens"] is None
            and route["service"] == feather.SERVICE
            and len(forced) < 5
        ):
            forced.append(policy.fingerprint(body))
            if len(forced) < 5:
                return {"error": "HTTP 429", "halt": False}
        text = body["messages"][1]["content"]
        if text.startswith("{") and '"本人账本":' in text and '"今晚用餐":' not in text:
            answer = inline_answer(json.loads(text))
            sample = launch41.offline_reply(route, {"messages": [{}, {"content": ""}]})
            return dict(sample, raw=policy.encode(answer))
        return previous.simulate(route, body)

    def simulate(route, body):
        call = synthetic(route, body)
        if route["max_tokens"] is None:
            if "max_tokens" in body or "max_completion_tokens" in body:
                raise ValueError("演练请求仍设置输出上限")
            if not call.get("error") and route["model"] not in tested_models:
                # Valid JSON with padding exceeds both former application ceilings.
                call.update(output=512, raw=" " * 1500 + call["raw"])
                tested_models.add(route["model"])
        elif body.get("max_tokens") != 256:
            raise ValueError("中断日输出配置不符")
        if route["service"] == feather.SERVICE and not call.get("error"):
            if (
                call["provider"] != feather.SERVICE
                or body["chat_template_kwargs"]["enable_thinking"]
            ):
                raise ValueError("模拟渠道或推理设置不符")
            call["cost"] = routes16.estimate(route, 1, call["input"], call["output"])
        return call

    with tempfile.TemporaryDirectory(prefix="LifeLab49f-") as directory:
        folder = Path(directory)
        journal = meter21.Journal(folder / "study.sqlite", spec)
        with closing(journal.db) as db:
            with db:
                for table in ("frames", "decisions"):
                    source = old.execute(
                        f"SELECT * FROM {table} WHERE id=1 AND day BETWEEN ? AND ?",
                        (day - 7, day - 1),
                    )
                    db.executemany(f"INSERT INTO {table} VALUES(?,?,?,?)", source)
                rows = old.execute(
                    "SELECT * FROM calls WHERE k GLOB ? ORDER BY rowid", (prefix,)
                ).fetchall()
                if len(rows) != spec["continuation49f"]["unfinishedDayCalls"]:
                    raise ValueError("中断日回执数量不符")
                inherited_errors = sum(
                    bool(server.unpack(row[4]).get("error")) for row in rows
                )
                db.executemany("INSERT INTO calls VALUES(?,?,?,?,?,?,?)", rows)
                db.execute(
                    "CREATE TABLE positions48(k PRIMARY KEY,model,messagesHash,presentation)"
                )
                positions = old.execute(
                    "SELECT * FROM positions48 WHERE k GLOB ?", (prefix,)
                )
                db.executemany("INSERT INTO positions48 VALUES(?,?,?,?)", positions)
            runtime = dict(
                plan,
                models=[
                    dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in spec["models"]
                ],
            )
            with (
                study.runtime(spec, folder),
                patch.dict(launch21.STAGES, {"formal": ([210801], first)}),
            ):
                meter = launch28.ReliableMeter(
                    journal, runtime, launch40.budget(spec), simulate, offline=True
                )
                launch28.simulate(
                    journal,
                    runtime,
                    meter,
                    session_type=menu41.MenuSession,
                    settings=spec["settings"],
                    stage="offline49f",
                )
            if (
                db.execute(
                    "SELECT * FROM calls ORDER BY rowid LIMIT ?", (len(rows),)
                ).fetchall()
                != rows
            ):
                raise ValueError("演练改写了已有回执")
            if len(forced) != 5 or len(set(forced)) != 1:
                raise ValueError("连续限流重试时请求体发生变化")
        if tested_models != {r["model"] for r in spec["models"]}:
            raise ValueError("未覆盖全部模型")
        results = [verify_day(folder, spec, d) for d in range(day, first + 1)]
        retries = sum(r["networkRetries"] + r["surveyNetworkRetries"] for r in results)
        if retries != inherited_errors + 4:
            raise ValueError("继承的传输错误和新增模拟限流没有全部恢复")
        return {"replays": results, "longResponses": sorted(tested_models)}
