"""Use real interrupted-day receipts plus synthetic replies in an isolated journal."""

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
from ..v49e import feather
from ..v49g import checks as prior
from . import study

verify_surveys = prior.verify_surveys


def verify_day(folder, spec, day):
    if day <= 337:
        return prior.verify_day(folder, spec, day)
    with patch.object(prior, "study", study):
        return prior.verify_day(folder, spec, day)


def rehearse(plan, spec, old):
    boundary = spec["continuation49h"]
    day = boundary["closedDays"]["210801"] + 1
    prefix = f"210801/{day}/*"

    def simulate(route, body):
        if "max_tokens" in body or "max_completion_tokens" in body:
            raise ValueError("请求输出参数发生变化")
        text = body["messages"][1]["content"]
        if text.startswith("{") and '"本人账本":' in text and '"今晚用餐":' not in text:
            answer = inline_answer(json.loads(text))
            sample = launch41.offline_reply(route, {"messages": [{}, {"content": ""}]})
            call = dict(sample, raw=policy.encode(answer))
        else:
            call = previous.simulate(route, body)
        if route["service"] == feather.SERVICE:
            call["cost"] = routes16.estimate(route, 1, call["input"], call["output"])
        return call

    with tempfile.TemporaryDirectory(prefix="LifeLab49h-") as directory:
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
                if len(rows) != spec["continuation49h"]["unfinishedDayCalls"]:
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
                patch.dict(launch21.STAGES, {"formal": ([210801], day + 1)}),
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
                    stage="offline49h",
                )
            if (
                db.execute(
                    "SELECT * FROM calls ORDER BY rowid LIMIT ?", (len(rows),)
                ).fetchall()
                != rows
            ):
                raise ValueError("演练改写了已有回执")
        results = [verify_day(folder, spec, d) for d in (day, day + 1)]
        if (
            sum(r["networkRetries"] + r["surveyNetworkRetries"] for r in results)
            != inherited_errors
        ):
            raise ValueError("演练重试数量不符")
        return {"importedDayReceipts": len(rows), "replays": results}
