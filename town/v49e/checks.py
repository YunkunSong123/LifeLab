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
from ..v49b import checks as previous
from ..v49c import checks as replay
from . import feather, study


def verify_day(folder, spec, day):
    with patch.object(replay, "study", study):
        return replay.verify_day(folder, spec, day)


def rehearse(plan, spec, old):
    day = spec["continuation49e"]["closedDays"]["210801"] + 1
    prefix = f"210801/{day}/*"
    forced = []

    def synthetic(route, body):
        if route["service"] == feather.SERVICE and len(forced) < 5:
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
        if route["service"] == feather.SERVICE and not call.get("error"):
            if (
                call["provider"] != feather.SERVICE
                or body["chat_template_kwargs"]["enable_thinking"]
            ):
                raise ValueError("模拟渠道或推理设置不符")
            call["cost"] = routes16.estimate(route, 1, call["input"], call["output"])
        return call

    with tempfile.TemporaryDirectory(prefix="LifeLab49e-") as directory:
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
                if len(rows) != spec["continuation49e"]["unfinishedDayCalls"]:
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
                    stage="offline49e",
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
        result = verify_day(folder, spec, day)
        if result["networkRetries"] != inherited_errors + 4:
            raise ValueError("继承的传输错误和新增模拟限流没有全部恢复")
        return result
