"""Interrupted-day rehearsal in a temporary journal and independent receipt replay."""

import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from .. import (
    launch21,
    launch28,
    launch40,
    launch41,
    menu41,
    meter21,
    policy,
    proof39,
    replay35,
    routes16,
    server,
)
from ..v45.offline import inline_answer
from ..v48c.recovery import read_only
from ..v49b import checks as previous
from . import study
from .limits import QWEN

PREFIX = "210801/324/*"


def verify_day(folder, spec, day=324):
    """Reconstruct a full non-survey day, including every physical retry."""
    if day % 30 == 0:
        raise ValueError("请使用带问卷的整期核验")
    with read_only(folder) as db:
        db.execute("BEGIN")
        frames = db.execute(
            "SELECT model,log FROM frames JOIN decisions USING(id,day) "
            "WHERE id=1 AND day IN (?,?) ORDER BY day",
            (day - 1, day),
        ).fetchall()
        if len(frames) != 2:
            raise ValueError(f"第 {day} 天尚未结算")
        initial = server.unpack(frames[0][0])
        world, log = (server.unpack(blob) for blob in frames[1])
        calls = db.execute(
            "SELECT k,model,digest,fee,reply FROM calls WHERE k GLOB ?", (f"210801/{day}/*",)
        ).fetchall()
    with study.runtime(spec, folder), closing(sqlite3.connect(":memory:")) as scratch:
        bounds = {"start": day - 1, "end": day, "seed": 210801, "cap": launch40.budget(spec)}
        scratch.execute("CREATE TABLE meta(id,spec)")
        scratch.execute("INSERT INTO meta VALUES(1,?)", (policy.encode(bounds),))
        scratch.execute("CREATE TABLE calls(k PRIMARY KEY,model,digest,fee,reply)")
        scratch.executemany("INSERT INTO calls VALUES(?,?,?,?,?)", calls)
        result = replay35.check(scratch, [(world, log)], initial=initial)
        if not result["ok"] or result["worldReplays"] != [day]:
            raise ValueError(result["errors"][:3])
        proof39.verify_day(world, log, initial["invites39"])
    return result


def rehearse(plan, spec):
    forced = []

    def simulate(route, body):
        if route["model"] == QWEN and len(forced) < 5:
            forced.append(policy.fingerprint(body))
            if len(forced) < 5:
                return {"error": "HTTP 429", "halt": False}
        text = body["messages"][1]["content"]
        if text.startswith("{") and '"本人账本":' in text and '"今晚用餐":' not in text:
            answer = inline_answer(json.loads(text))
            sample = launch41.offline_reply(route, {"messages": [{}, {"content": ""}]})
            return dict(sample, raw=policy.encode(answer))
        return previous.simulate(route, body)

    with tempfile.TemporaryDirectory(prefix="LifeLab49c-") as directory:
        folder = Path(directory)
        journal = meter21.Journal(folder / "study.sqlite", spec)
        with closing(journal.db) as db, read_only(study.parent.FOLDER) as old:
            with db:
                for table in ("frames", "decisions"):
                    source = old.execute(
                        f"SELECT * FROM {table} WHERE id=1 AND day BETWEEN 317 AND 323"
                    )
                    db.executemany(f"INSERT INTO {table} VALUES(?,?,?,?)", source)
                rows = old.execute(
                    "SELECT * FROM calls WHERE k GLOB ? ORDER BY rowid", (PREFIX,)
                ).fetchall()
                if len(rows) != spec["continuation49c"]["unfinishedDayCalls"]:
                    raise ValueError("中断日回执数量不符")
                db.executemany("INSERT INTO calls VALUES(?,?,?,?,?,?,?)", rows)
                db.execute(
                    "CREATE TABLE positions48(k PRIMARY KEY,model,messagesHash,presentation)"
                )
                positions = old.execute("SELECT * FROM positions48 WHERE k GLOB ?", (PREFIX,))
                db.executemany("INSERT INTO positions48 VALUES(?,?,?,?)", positions)
            runtime = dict(
                plan, models=[dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in plan["models"]]
            )
            with (
                study.runtime(spec, folder),
                patch.dict(launch21.STAGES, {"formal": ([210801], 324)}),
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
                    stage="offline49c",
                )
            if (
                db.execute("SELECT * FROM calls ORDER BY rowid LIMIT ?", (len(rows),)).fetchall()
                != rows
            ):
                raise ValueError("演练改写了已有回执")
            if len(forced) != 5 or len(set(forced)) != 1:
                raise ValueError("连续限流重试时请求体发生变化")
        result = verify_day(folder, spec)
        if result["networkRetries"] != 16:
            raise ValueError("12 次继承和 4 次模拟的限流没有全部恢复")
        return result
