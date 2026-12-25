"""Preserve the stopped 0.30 ledger and fork it once, including unfinished-day calls."""

import hashlib
import json
import sqlite3
from contextlib import closing

from . import launch21, launch29, policy

PARENT = launch21.ROOT / "runs/formal30b"


def provenance(spec):
    parent = launch29.read(launch21.ROOT / "plan" / (PARENT.name + ".json"))
    path = PARENT / "study.sqlite"
    wal = PARENT / "study.sqlite-wal"
    if not (PARENT / "PAUSE").is_file() or (wal.exists() and wal.stat().st_size):
        raise ValueError("原账本未冻结")
    if parent != launch29.read(PARENT / "manifest.json"):
        raise ValueError("原登记与原目录不符")
    changed = {k for k in spec if spec[k] != parent.get(k)}
    if changed != {"source", "stage", "decisionProtocol"}:
        raise ValueError("续跑不能更改居民、世界、预算或计费设置")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        if json.loads(db.execute("SELECT spec FROM meta").fetchone()[0]) != parent:
            raise ValueError("原始数据库登记不符")
        days = dict(db.execute("SELECT id,max(day) FROM frames GROUP BY id"))
        n, done, billed, fee = db.execute(
            "SELECT count(*),count(reply),count(fee),sum(fee) FROM calls"
        ).fetchone()
        if days != {1: 12, 2: 0} or not n == done == billed == 5036:
            raise ValueError("原始进度、回执或费用不完整")
    return {
        "parent": policy.fingerprint(parent),
        "databaseSha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "days": {str(k): v for k, v in days.items()},
        "inheritedCalls": n,
        "costIncludedInCalls": round(fee, 10),
    }


def prepare(folder, spec):
    """Only the new database receives the revised manifest. Never change a receipt."""
    path = folder / "study.sqlite"
    source = (PARENT / "study.sqlite").as_uri() + "?mode=ro"
    if not path.exists():
        temporary = folder / "copy.sqlite"
        if temporary.exists():
            raise ValueError("存在未完成的账本副本，请先检查")
        with (
            closing(sqlite3.connect(source, uri=True)) as old,
            closing(sqlite3.connect(temporary)) as new,
        ):
            old.backup(new)
            with new:
                new.execute("UPDATE meta SET spec=? WHERE id=1", (policy.encode(spec),))
        temporary.rename(path)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        if json.loads(db.execute("SELECT spec FROM meta").fetchone()[0]) != spec:
            raise ValueError("续跑登记不符")
        db.execute("ATTACH DATABASE ? AS original", (source,))
        for table in ("calls", "frames", "worlds", "decisions"):
            # Tables are append-only once the parent ledger is settled.
            missing = db.execute(
                f"SELECT * FROM original.{table} EXCEPT SELECT * FROM main.{table} "
                f"WHERE rowid <= (SELECT max(rowid) FROM original.{table}) LIMIT 1"
            ).fetchone()
            if missing:
                raise ValueError(f"继承的 {table} 缺失或发生改动")
