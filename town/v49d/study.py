"""Seal a 0.49c snapshot and reuse its decisions, fees and model-local queues."""

import hashlib
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from unittest.mock import patch

from .. import launch29, launch40, policy
from ..v48c.recovery import read_only
from ..v49b import study as archive
from ..v49c import study as parent
from ..v49c import transport
from .pace import RECOVERY, QwenPace

ROOT = parent.ROOT
FOLDER = ROOT / "runs/formal49d"
OUTPUT = ROOT / "output/occupation49d"
REGISTRATION = ROOT / "plan/formal49d.json"
MANIFEST = "27ffe231c63602f67341043a607a3116d9bdbd2ffd27e6f9655cfa04ac79de70"
ANCESTORS = (archive.parent.FOLDER, archive.FOLDER, parent.FOLDER)


def candidate(plan):
    spec = parent.candidate(plan)
    if (
        not (parent.FOLDER / "PAUSE").is_file()
        or policy.fingerprint(spec) != MANIFEST
        or launch29.read(parent.REGISTRATION) != spec
    ):
        raise ValueError("0.49c 未暂停或登记条件已变化")
    launch40.verify_archive(parent.FOLDER / "town-source.zip", spec)
    digest = launch40.database_hash(parent.FOLDER)
    count, spent = launch40.ledger(parent.FOLDER, spec, {1: 323, 2: 0})
    with read_only(parent.FOLDER) as db:
        unfinished = db.execute(
            "SELECT COUNT(*) FROM calls WHERE k GLOB '210801/324/*'"
        ).fetchone()[0]
    old = spec["continuation49c"]
    if count - unfinished != old["importedCalls"] - old["unfinishedDayCalls"]:
        raise ValueError("父库存在第 324 天以外的新增请求")
    if not old["includedInLedger"] <= spent < launch40.budget(spec):
        raise ValueError("续跑经费异常")
    spec.update(stage=FOLDER.name, predecessor=MANIFEST)
    spec["continuation49d"] = {
        "stage": parent.FOLDER.name,
        "database": digest,
        "closedDays": old["closedDays"],
        "importedCalls": count,
        "includedInLedger": spent,
        "unfinishedDayCalls": unfinished,
    }
    spec["recovery49d"] = RECOVERY
    for path in sorted(Path(__file__).parent.glob("*.py")):
        spec["source"][f"v49d/{path.stem}"] = hashlib.sha256(path.read_bytes()).hexdigest()
    return spec


@contextmanager
def storage():
    # Use the same immutable backup and row comparison as the earlier continuations.
    with (
        patch.object(archive.parent, "FOLDER", parent.FOLDER),
        patch.multiple(
            archive,
            FOLDER=FOLDER,
            REGISTRATION=REGISTRATION,
            OUTPUT=OUTPUT,
            runtime=partial(archive.runtime, folder=FOLDER),
        ),
    ):
        yield


@contextmanager
def runtime(spec, folder=FOLDER):
    with (
        patch.multiple(parent, REGISTRATION=REGISTRATION, OUTPUT=OUTPUT),
        patch.object(transport, "Pace", QwenPace),
        parent.runtime(spec, folder),
    ):
        yield
