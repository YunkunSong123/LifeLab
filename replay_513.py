"""Check all settled days and the incomplete work batch using the archived runtime only."""

import json
import sqlite3
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent
FOLDER = ROOT / "runs/formal34"
ARCHIVE = FOLDER / "town-source.zip"
OUTPUT = ROOT / "output/audit42"
sys.path.insert(0, str(ARCHIVE))
from town import screen15

screen15.ROOT = ROOT
from output.pause34 import verify
from town import (
    admit21,
    engine,
    launch40,
    policy,
    replay35,
    routes16,
    server,
    session33,
)

CONTROL = json.loads((ROOT / "output/menu41/control34.json").read_text("utf8"))


def unfinished():
    with (
        closing(sqlite3.connect(verify.DB, uri=True)) as db,
        closing(sqlite3.connect(":memory:")) as cached,
    ):
        cached.execute("CREATE TABLE calls(k PRIMARY KEY,model,digest,fee,reply)")
        cached.executemany(
            "INSERT INTO calls VALUES(?,?,?,?,?)",
            db.execute(
                "SELECT k,model,digest,fee,reply FROM calls WHERE k GLOB '210801/514/*'"
            ),
        )
        state = server.unpack(
            db.execute("SELECT model FROM frames WHERE id=1 AND day=513").fetchone()[0]
        )
        plan = admit21.plan21()
        plan["models"] = [
            dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in plan["models"]
        ]
        bounds = {"cap": launch40.budget(verify.SPEC), "seed": 210801, "end": 514}
        meter = replay35.Receipts(cached, plan, bounds, 514)
        failures = []

        class BatchExamined(Exception):
            pass

        def batch(fn, items):
            for item in items:
                try:
                    fn(item)
                except ValueError as exc:
                    failures.append(str(exc))
            raise BatchExamined

        session = session33.ContinuingSession(
            state, plan, SimpleNamespace(map=batch), meter
        )
        try:
            engine.advance(state, decisions=session)
        except BatchExamined:
            pass
        assert meter.used == meter.calls.keys() and len(meter.used) == 101
        assert len(failures) == 1 and failures[0].startswith("210801/514/56/work ")
        return {
            "calls": len(meter.used),
            "exactErrors": failures,
            "validWindows": len(session.log),
            "fee": round(meter.fee, 10),
        }


def main():
    if not __debug__ or not (FOLDER / "PAUSE").is_file():
        raise RuntimeError("需开启断言，并保留正式暂停标记")
    assert str(ARCHIVE) in engine.__file__ and verify.FOLDER == FOLDER
    assert launch40.database_hash(FOLDER) == CONTROL["databaseSHA256"]
    launch40.verify_archive(ARCHIVE, verify.SPEC)
    assert policy.fingerprint(verify.SPEC) == CONTROL["registrationFingerprint"]
    calls, cost = launch40.ledger(FOLDER, verify.SPEC, {1: 513, 2: 0})
    OUTPUT.mkdir(parents=True, exist_ok=True)
    partial = unfinished()
    tasks = [(1, 0, 0), (2, 0, 0)] + [(1, d, min(d + 3, 513)) for d in range(1, 514, 4)]
    checks = []
    with ProcessPoolExecutor(max_workers=6) as pool:
        for row in pool.map(verify.audit_batch, tasks):
            print(row["world"], row["end"], row["replay"]["windows"], flush=True)
            checks.append(row)
    metrics = Counter()
    for row in checks:
        metrics.update(row["metrics"])
    days = [d for row in checks for d in row["replay"]["worldReplays"]]
    assert days == list(range(1, 514))
    surveys = sum(row["surveyCalls"] for row in checks)
    decisions = sum(row["replay"]["verifiedCalls"] for row in checks)
    assert surveys + decisions + partial["calls"] == calls
    total = (
        sum(row["surveyCost"] + row["replay"]["fee"] for row in checks) + partial["fee"]
    )
    assert (
        abs(total - cost) < 1e-7
        and launch40.database_hash(FOLDER) == CONTROL["databaseSHA256"]
    )
    result = {
        "control": CONTROL,
        "replayedDays": len(days),
        "surveyCalls": surveys,
        "decisionCalls": decisions,
        "decisionMetrics": metrics,
        "partialDay": partial,
        "networkRetries": sum(
            row["surveyRetries"] + row["replay"]["networkRetries"] for row in checks
        ),
    }
    print(result)
    result["batches"] = checks
    (OUTPUT / "replay.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), "utf8"
    )


if __name__ == "__main__":
    main()
