"""Exercise the interrupted day with real receipts and a throwaway offline journal."""

import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from .. import (
    confirm33,
    launch21,
    launch28,
    launch40,
    launch41,
    menu41,
    meter21,
    offline44,
    policy,
    proof39,
    replay35,
    reply39,
    routes16,
    server,
)
from ..v45 import offline
from ..v48c.recovery import read_only
from . import study

PREFIX = "210801/142/"
WINDOW = PREFIX + "43/social"


def bounds(spec):
    return {"seed": 210801, "start": 141, "end": 142, "cap": launch40.budget(spec)}


def simulate(route, body):
    text = body["messages"][1]["content"]
    if not text.startswith("{") or ('"服务选项":' not in text and '"本人账本":' not in text):
        return offline44.simulate_reply(route, body)
    obs = json.loads(text)
    if "服务选项" in obs:
        options = {item["服务"]: item["编号"] for item in obs["服务选项"]}
        answer = {"extra": options[offline.DECLINE]}
    else:
        answer = offline.inline_answer(obs)
        leisure = obs["可选顶层字段及合法值"].get("leisure")
        if leisure:
            answer["leisure"] = leisure[0]["编号"]
    receipt = launch41.offline_reply(route, {"messages": [{}, {"content": ""}]})
    return dict(receipt, raw=policy.encode(answer))


def rehearse(plan, spec):
    # No provider, paid journal or new world is reachable from the simulated meter.
    with tempfile.TemporaryDirectory(prefix="LifeLab49b-") as directory:
        folder = Path(directory)
        journal = meter21.Journal(folder / "study.sqlite", spec)
        with closing(journal.db) as db, read_only(study.parent.FOLDER) as old:
            with db:
                for table in ("frames", "decisions"):
                    records = old.execute(
                        f"SELECT * FROM {table} WHERE id=1 AND day BETWEEN 135 AND 141"
                    )
                    db.executemany(f"INSERT INTO {table} VALUES(?,?,?,?)", records)
                calls = old.execute(
                    "SELECT * FROM calls WHERE k GLOB ? ORDER BY rowid", (PREFIX + "*",)
                ).fetchall()
                if len(calls) != spec["continuation49b"]["unfinishedDayCalls"]:
                    raise ValueError("中断日回执数不符")
                db.executemany("INSERT INTO calls VALUES(?,?,?,?,?,?,?)", calls)
                db.execute(
                    "CREATE TABLE positions48(k PRIMARY KEY,model,messagesHash,presentation)"
                )
                positions = old.execute("SELECT * FROM positions48 WHERE k GLOB ?", (PREFIX + "*",))
                db.executemany("INSERT INTO positions48 VALUES(?,?,?,?)", positions)
            runtime = dict(
                plan, models=[dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in plan["models"]]
            )
            meter = launch28.ReliableMeter(
                journal, runtime, launch40.budget(spec), simulate, offline=True
            )
            with (
                study.runtime(spec, folder),
                patch.dict(launch21.STAGES, {"formal": ([210801], 142)}),
            ):
                launch28.simulate(
                    journal,
                    runtime,
                    meter,
                    session_type=menu41.MenuSession,
                    settings=spec["settings"],
                    stage="offline49b",
                )
            if (
                db.execute("SELECT * FROM calls ORDER BY rowid LIMIT ?", (len(calls),)).fetchall()
                != calls
            ):
                raise ValueError("演练改写了原有请求")
        return verify_day(folder, spec)


def verify_day(folder, spec):
    """Use only day 142 for the independent replay. Include every physical request."""
    with read_only(folder) as db:
        db.execute("BEGIN")
        frames = db.execute(
            "SELECT model,log FROM frames JOIN decisions USING(id,day) "
            "WHERE id=1 AND day IN (141,142) ORDER BY day"
        ).fetchall()
        if len(frames) != 2:
            raise ValueError("第 142 天尚未结算")
        previous = server.unpack(frames[0][0])
        world, log = (server.unpack(blob) for blob in frames[1])
        calls = db.execute(
            "SELECT k,model,digest,fee,reply FROM calls WHERE k GLOB ?", (PREFIX + "*",)
        ).fetchall()
    with study.runtime(spec, folder), closing(sqlite3.connect(":memory:")) as scratch:
        scratch.execute("CREATE TABLE meta(id,spec)")
        scratch.execute("INSERT INTO meta VALUES(1,?)", (policy.encode(bounds(spec)),))
        scratch.execute("CREATE TABLE calls(k PRIMARY KEY,model,digest,fee,reply)")
        scratch.executemany("INSERT INTO calls VALUES(?,?,?,?,?)", calls)
        result = replay35.check(scratch, [(world, log)], initial=previous)
        if not result["ok"] or result["worldReplays"] != [142]:
            raise ValueError(result["errors"][:3])
        proof39.verify_day(world, log, previous["invites39"])
        row = log[WINDOW]
        obs = json.loads(row["messages"][1]["content"])
        steps = row["phases31"]
        if (
            {item["编号"] for item in obs["待回应邀约"]} != {60, 69}
            or "reply" not in confirm33.missed_fields(row)
            or reply39.decisions(row)
            or sum(step["phase"] == "reply" and "error" in step for step in steps) != 8
            or not any(step["phase"] == "action" for step in steps)
            or any(r["status"] != "valid" for r in log.values())
        ):
            raise ValueError("中断邀约的授权、重答或主动选择不符")
        result["interruptedWindow"] = {
            "key": WINDOW,
            "missed": confirm33.missed_fields(row),
            "authorizedReplies": reply39.decisions(row),
            "activeChoice": row["result"][0],
        }
    return result
