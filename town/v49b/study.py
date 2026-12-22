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
MANIFEST = "unavailable-in-offline-distribution"
DATABASE = "unavailable-in-offline-distribution"
TABLES = ("worlds", "frames", "decisions", "calls", "positions48")


def candidate(plan):
    raise RuntimeError("Historical run unavailable in the offline distribution")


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
    raise RuntimeError("Historical run unavailable in the offline distribution")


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
    raise RuntimeError("Historical run unavailable in the offline distribution")
