"""Verify the sealed retries and replay the reconstructed day without a provider."""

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
from ..v48c.recovery import read_only
from ..v49f import transport
from ..v49f.checks import verify_surveys
from . import study


def check_superseded(folder, spec, log, calls):
    boundary = spec["continuation49g"]
    excluded = set(boundary["superseded"])
    actual = [row for row in calls if row[0] in excluded]
    # Compare the full journal rows, including timestamps, even in rehearsals.
    with read_only(study.parent.FOLDER) as old, read_only(folder) as new:
        for key in excluded:
            sql = "SELECT * FROM calls WHERE k=?"
            if (
                old.execute(sql, (key,)).fetchone()
                != new.execute(sql, (key,)).fetchone()
            ):
                raise ValueError("留档重答发生变化 " + key)
    if (
        len(actual) != len(excluded)
        or round(sum(r[3] for r in actual), 10) != boundary["supersededFeeIncluded"]
    ):
        raise ValueError("留档重答数量或费用不符")
    for window in {k.rsplit("/", 2)[0] for k in excluded}:
        steps = log[window]["phases31"]
        actions = [step for step in steps if step["phase"] == "action"]
        if len(actions) != 1 or actions[0]["attempt"] != 1 or "error" in actions[0]:
            raise ValueError("未按首次合规行动结算 " + window)
    return [row for row in calls if row[0] not in excluded]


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
    if day == 337:
        calls = check_superseded(folder, spec, log, calls)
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
    if day == 337:
        boundary = spec["continuation49g"]
        result["archivedRetries"] = len(boundary["superseded"])
        result["archivedCostInLedger"] = boundary["supersededFeeIncluded"]
    return result


def rehearse(plan, spec, old):
    day = 337
    prefix = "210801/337/*"
    requested = []

    def simulate(route, body):
        # Exercise actual target validation rather than bypassing the roster.
        prompt = body["messages"][1]["content"]
        roster = prompt.split("可选人物编号和姓名\n", 1)
        if len(roster) != 2:
            raise ValueError("遇到预期之外的新请求")
        requested.append(policy.fingerprint(body))
        selection = {"to": roster[1].split()[0]}
        if "\nact " in prompt:
            selection["act"] = prompt.split("\nact ", 1)[1].split()[0]
        sample = launch41.offline_reply(route, {"messages": [{}, {"content": ""}]})
        return dict(sample, raw=policy.encode(selection))

    with tempfile.TemporaryDirectory(prefix="LifeLab49g-") as directory:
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
                if len(rows) != spec["continuation49g"]["unfinishedDayCalls"]:
                    raise ValueError("中断日回执数量不符")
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
                patch.dict(launch21.STAGES, {"formal": ([210801], day)}),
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
                    stage="offline49g",
                )
            if (
                db.execute(
                    "SELECT * FROM calls ORDER BY rowid LIMIT ?", (len(rows),)
                ).fetchall()
                != rows
            ):
                raise ValueError("演练改写了已有回执")
            if len(requested) != 3:
                raise ValueError("未能只补齐三名居民的社交对象选择")
        result = verify_day(folder, spec, day)
        if result["verifiedCalls"] + result["archivedRetries"] != len(rows) + 3:
            raise ValueError("付费回执与离线重放未对齐")
        return {"replay": result, "syntheticTargetRequests": requested}
