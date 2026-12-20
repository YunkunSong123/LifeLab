"""Seal 0.49h and continue from its last committed day and exact outstanding-day receipts."""

import hashlib
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from unittest.mock import patch

from .. import launch29, launch40, policy
from ..v48c.recovery import read_only
from ..v49b import study as archive
from ..v49h import study as parent
from . import concurrency

ROOT = parent.ROOT
FOLDER = ROOT / "runs/formal49i"
OUTPUT = ROOT / "output/occupation49i"
REGISTRATION = ROOT / "plan/formal49i.json"
MANIFEST = "6c37d14028d6e5250d167e23f16c341ed48c694892a92e117c1d5fd87407fa40"
ANCESTORS = (*parent.ANCESTORS, parent.FOLDER)
budget = parent.budget


def transition(db):
    boundary = parent.transition(db)
    if boundary["closedDays"]["210801"] != 344:
        raise ValueError("0.49h 中断日不符")
    boundary["stage"] = parent.FOLDER.name
    return boundary


def specification(plan, boundary):
    spec = parent.candidate(plan)
    if (
        policy.fingerprint(spec) != MANIFEST
        or launch29.read(parent.REGISTRATION) != spec
    ):
        raise ValueError("0.49h 记录或配置发生变化")
    if not boundary["includedInLedger"] < budget(spec):
        raise ValueError("累计预算不足")
    spec.update(stage=FOLDER.name, predecessor=MANIFEST)
    spec["continuation49i"] = boundary
    spec["adaptive49i"] = concurrency.SETTINGS
    for path in sorted(Path(__file__).parent.glob("*.py")):
        spec["source"][f"v49i/{path.stem}"] = hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
    return spec


def candidate(plan):
    if not (parent.FOLDER / "PAUSE").is_file():
        raise ValueError("应先暂停 0.49h 并等待全部回执落库")
    with read_only(parent.FOLDER) as db:
        boundary = transition(db)
    boundary["database"] = launch40.database_hash(parent.FOLDER)
    old = launch29.read(parent.REGISTRATION)
    launch40.verify_archive(parent.FOLDER / "town-source.zip", old)
    ledger = launch40.ledger(
        parent.FOLDER, old, {1: boundary["closedDays"]["210801"], 2: 0}
    )
    if ledger != (boundary["importedCalls"], boundary["includedInLedger"]):
        raise ValueError("原账本费用或回执有误")
    return specification(plan, boundary)


@contextmanager
def storage():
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
        parent.runtime(spec, folder),
        concurrency.protocol(),
    ):
        yield
