"""Offline verification of the isolated social trial, including day-zero questionnaires."""

import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import closing
from types import SimpleNamespace

from . import (
    admit21,
    audit30,
    guard38,
    launch21,
    launch29,
    launch38,
    mail35,
    policy,
    probes21,
    replay35,
    routes16,
    server,
    settle35,
    traffic37,
)


def verify(folder, spec, *, end=None):
    path = folder / "study.sqlite"
    trial = spec["stage"] in (
        "probe38b", "probe39", "probe39b", "probe40", "probe40b", "offline44"
    )
    trial = trial or spec["stage"].startswith("probe44")
    last = end if end is not None else spec["days"]
    seed = spec["seed"] if trial else launch21.STAGES["formal"][0][0]
    limit = (
        spec["cap"]
        if trial
        else spec["combinedLimit"] - sum(spec["previousSpend"].values())
    )
    bounds = {"cap": limit, "start": 0, "end": last, "seed": seed}
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        if spec != json.loads(db.execute("SELECT spec FROM meta").fetchone()[0]):
            raise ValueError("数据库与核验版本不符")
        frames = db.execute(
            "SELECT day, model, log, surveys FROM frames JOIN decisions USING(id,day) "
            "WHERE id=1 AND day<=? ORDER BY day",
            (last,),
        ).fetchall()
        if [r[0] for r in frames] != list(range(last + 1)) or not last:
            raise ValueError("日末存档或决策缺失")
        initial = server.unpack(frames[0][1])
        if (
            initial["day"]
            or not initial["cfg"]["simple38"]
            or any(p.get("sent30") or p.get("unread30") for p in initial["people"])
        ):
            raise ValueError("初始世界不干净")
        days = [(server.unpack(f), server.unpack(log)) for _, f, log, _ in frames[1:]]
        traffic = traffic37.report(db, end=last)
        counts, previous = Counter(), {}
        for world, log in days:
            metrics, errors = audit30.check_day(world, log, previous)
            if errors or dict(metrics) != world["decisionAudit"]:
                raise ValueError(f"日结算不符 {errors}")
            guard38.check_frequency(db, 1, world["day"], metrics, log)
            for row in log.values():
                launch21.count_decision(counts, row)
        calls = db.execute(
            "SELECT k,model,digest,fee,reply FROM calls WHERE k LIKE ? "
            "AND CAST(substr(k,8,instr(substr(k,8),'/')-1) AS INTEGER)<=?",
            (f"{seed}/%", last),
        ).fetchall()
        if (
            trial
            and len(calls) != db.execute("SELECT count(*) FROM calls").fetchone()[0]
        ):
            raise ValueError("验证库存在额外请求")
    plan = admit21.plan21()
    plan["models"] = [
        dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in plan["models"]
    ]
    with closing(sqlite3.connect(":memory:")) as scratch:
        scratch.execute("CREATE TABLE meta(id,spec)")
        scratch.execute("INSERT INTO meta VALUES(1,?)", (json.dumps(bounds),))
        scratch.execute("CREATE TABLE calls(k PRIMARY KEY,model,digest,fee,reply)")
        scratch.executemany("INSERT INTO calls VALUES(?,?,?,?,?)", calls)
        scratch.execute("DELETE FROM calls WHERE k NOT LIKE '%/probe/%'")
        receipts = replay35.Receipts(scratch, plan, bounds, last)
        routes = spec["assignments"][str(seed)]
        for state, (_, _, _, saved) in zip(
            [initial, *(w for w, _ in days)], frames, strict=True
        ):
            survey = probes21.collect(state, routes, SimpleNamespace(map=map), receipts)
            if survey != server.unpack(saved):
                raise ValueError("问卷回执或计分不符")
        if receipts.calls.keys() != receipts.used:
            raise ValueError("多余问卷回执")
        scratch.execute("DELETE FROM calls")
        scratch.executemany(
            "INSERT INTO calls VALUES(?,?,?,?,?)",
            (r for r in calls if "/probe/" not in r[0]),
        )
        replay = replay35.check(scratch, days, initial=initial)
    mail = mail35.trace(initial, days)
    trades = settle35.trace(initial, days)
    if not replay["ok"] or mail["errors"] or trades["errors"] or counts["回退"]:
        raise ValueError(
            (replay["errors"][:3], mail["errors"][:3], trades["errors"][:3])
        )
    if trial and not traffic["total"]["deliveredWithLabel"]:
        raise ValueError("简化社交未得到有效验证")
    return {
        "ok": True,
        "manifest": policy.fingerprint(spec),
        "calls": len(calls),
        "cost": round(sum(row[3] for row in calls), 10),
        "replay": replay,
        "traffic": traffic,
        "mail": mail["summary"],
        "trades": trades["summary"],
        "metrics": counts,
    }


def main():
    folder = launch38.TRIAL
    spec = launch38.trial_spec(launch38.candidate(admit21.plan21()))
    launch38.ledger(folder, spec, {1: launch38.TRIAL_DAYS})
    if (
        not (folder / "summary.json").exists()
        or launch29.read(folder / "manifest.json") != spec
    ):
        raise ValueError("验证未完整结束")
    proof = verify(folder, spec)
    proof["database"] = hashlib.sha256(
        (folder / "study.sqlite").read_bytes()
    ).hexdigest()
    (folder / "verified.json").write_text(
        json.dumps(proof, ensure_ascii=False, indent=2), "utf8"
    )
    print(proof["metrics"], proof["traffic"]["total"], proof["cost"])


if __name__ == "__main__":
    main()
