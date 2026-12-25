"""Use a temporary journal to replay the actual interrupted day, plus synthetic rate limits."""

import json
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
    routes16,
    server,
)
from ..v45.offline import inline_answer
from ..v48c.recovery import read_only
from ..v49b import checks as previous
from ..v49c import checks as replay
from ..v49c.limits import QWEN
from . import study


def verify_day(folder, spec, day=324):
    with patch.object(replay, "study", study):
        return replay.verify_day(folder, spec, day)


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

    with tempfile.TemporaryDirectory(prefix="LifeLab49d-") as directory:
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
                    "SELECT * FROM calls WHERE k GLOB ? ORDER BY rowid", (replay.PREFIX,)
                ).fetchall()
                if len(rows) != spec["continuation49d"]["unfinishedDayCalls"]:
                    raise ValueError("中断日回执数量不符")
                inherited_errors = sum(bool(server.unpack(row[4]).get("error")) for row in rows)
                db.executemany("INSERT INTO calls VALUES(?,?,?,?,?,?,?)", rows)
                db.execute(
                    "CREATE TABLE positions48(k PRIMARY KEY,model,messagesHash,presentation)"
                )
                positions = old.execute("SELECT * FROM positions48 WHERE k GLOB ?", (replay.PREFIX,))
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
                    stage="offline49d",
                )
            if (
                db.execute("SELECT * FROM calls ORDER BY rowid LIMIT ?", (len(rows),)).fetchall()
                != rows
            ):
                raise ValueError("演练改写了已有回执")
            if len(forced) != 5 or len(set(forced)) != 1:
                raise ValueError("连续限流重试时请求体发生变化")
        result = verify_day(folder, spec)
        if result["networkRetries"] != inherited_errors + 4:
            raise ValueError("继承的传输错误和新增模拟限流没有全部恢复")
        return result
