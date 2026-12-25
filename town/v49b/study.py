"""One continuation of the sealed day-141 study. All imported fees stay in calls."""

import hashlib
import json
import sqlite3
import tempfile
import zipfile
from contextlib import closing, contextmanager
from pathlib import Path
from unittest.mock import patch

from .. import launch21, launch29, launch30, launch40, launch44, policy
from ..v48 import study as base
from ..v48c.recovery import read_only
from ..v49a import study as parent
from . import invitations

ROOT = launch21.ROOT
FOLDER = ROOT / "runs/formal49b"
OUTPUT = ROOT / "output/occupation49b"
REGISTRATION = ROOT / "plan/formal49b.json"
MANIFEST = "35ec08f65c9bce204a3b1278126a7c6fcaddc1616a5daca0bd1029d75d76455d"
DATABASE = "77fffa0b1e7fdfd7dda2e853190a4fa7c7691a6fa4360fac6f9b6ea428dabc85"
TABLES = ("worlds", "frames", "decisions", "calls", "positions48")


def candidate(plan):
    spec = launch29.read(parent.REGISTRATION)
    if policy.fingerprint(spec) != MANIFEST or launch40.database_hash(parent.FOLDER) != DATABASE:
        raise ValueError("0.49a 登记或原始账本发生变化")
    count, spent = launch40.ledger(parent.FOLDER, spec, {1: 141, 2: 0})
    if (count, spent) != (75187, 57.243164904):
        raise ValueError("续跑的请求数或已计费用不符")
    archive = parent.FOLDER / "town-source.zip"
    launch40.verify_archive(archive, spec)
    with zipfile.ZipFile(archive) as frozen:
        for name in spec["source"]:
            path = f"town/{name}.py"
            if (ROOT / path).read_bytes() != frozen.read(path):
                raise ValueError("前版冻结源码发生变化 " + name)
    current = launch30.specification(plan)
    for name in (
        "days",
        "models",
        "defaults",
        "assignments",
        "endpoints",
        "exchange",
        "maxAnswers",
        "minimumInterval",
        "networkRetries",
        "combinedLimit",
    ):
        if spec[name] != current[name]:
            raise ValueError("运行条件已改变 " + name)
    if spec["settings"] != launch44.SETTINGS or launch40.budget(spec) != 504.876834296:
        raise ValueError("世界设置或累计预算不符")

    spec.update(stage=FOLDER.name, predecessor=MANIFEST)
    spec["continuation49b"] = {
        "stage": parent.FOLDER.name,
        "database": DATABASE,
        "closedDays": {"210801": 141, "210802": 0},
        "importedCalls": count,
        "includedInLedger": spent,
        "unfinishedDayCalls": 301,
    }
    isolation = spec["decisionProtocol"]["formatIsolation"]
    isolation["onlyTextReceiptsExcept"] = {
        "stage": "social/reply",
        "condition": "all 8 attempts invalid, mix of verified length and stop text receipts",
        "reject": ["refusal", "redacted", "unknown finish", "unverified or missing receipt"],
        "outcome": "technical miss for the failed page, no reply, retain active choice",
        "countAgainstExistingLimits": True,
    }
    for path in sorted(Path(__file__).parent.glob("*.py")):
        spec["source"][f"v49b/{path.stem}"] = hashlib.sha256(path.read_bytes()).hexdigest()
    return spec


@contextmanager
def runtime(spec, folder=FOLDER):
    with (
        parent.version(spec),
        patch.multiple(base, FOLDER=folder, OUTPUT=OUTPUT, REGISTRATION=REGISTRATION),
        base.runtime(),
        invitations.protocol(folder, spec),
    ):
        yield


def verify_prefix(folder, spec, *, exact=False):
    """Row-by-row comparison also covers started/elapsed, BLOBs and menu order."""
    counts = {}
    with read_only(parent.FOLDER) as old, read_only(folder) as new:
        new.execute("BEGIN")
        if new.execute("SELECT id,spec FROM meta").fetchall() != [(1, policy.encode(spec))]:
            raise ValueError("续跑账本与登记不符")
        for table in TABLES:
            sql = f"SELECT rowid,* FROM {table} ORDER BY rowid"
            copied = new.execute(sql)
            counts[table] = 0
            for before in old.execute(sql):
                if before != copied.fetchone():
                    raise ValueError(f"续跑前缀变化 {table} rowid={before[0]}")
                counts[table] += 1
            if exact and copied.fetchone() is not None:
                raise ValueError("新库混入了额外数据 " + table)
    return counts


def register(spec):
    if FOLDER.exists() or REGISTRATION.exists():
        raise ValueError("已存在续跑目录或登记，禁止覆盖")
    with launch21.exclusive(FOLDER), tempfile.TemporaryDirectory(dir=FOLDER) as directory:
        temporary = Path(directory)
        path = temporary / "study.sqlite"
        with read_only(parent.FOLDER) as old, closing(sqlite3.connect(path)) as new:
            old.backup(new)
            with new:
                new.execute("UPDATE meta SET spec=? WHERE id=1", (policy.encode(spec),))
            if new.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("续跑副本完整性检查失败")
        copied = verify_prefix(temporary, spec, exact=True)
        path.rename(FOLDER / path.name)
        for target in (REGISTRATION, FOLDER / "manifest.json"):
            with target.open("x", encoding="utf8") as stream:
                json.dump(spec, stream, ensure_ascii=False, indent=2)
        with runtime(spec):
            launch44.archive_sources(FOLDER, spec)
        return copied


def verify_registration(spec):
    if launch29.read(REGISTRATION) != spec or launch29.read(FOLDER / "manifest.json") != spec:
        raise ValueError("续跑源码、登记或运行清单发生变化")
    return verify_prefix(FOLDER, spec)
