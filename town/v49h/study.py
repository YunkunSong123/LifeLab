"""Seal 0.49g and continue from its last committed day and exact outstanding-day receipts."""

import hashlib
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from unittest.mock import patch

from .. import launch29, launch40, policy
from ..v48c.recovery import read_only
from ..v49b import study as archive
from ..v49c.limits import QWEN
from ..v49e import study as ledger
from ..v49g import study as parent
from . import concurrency

ROOT = parent.ROOT
FOLDER = ROOT / "runs/formal49h"
OUTPUT = ROOT / "output/occupation49h"
REGISTRATION = ROOT / "plan/formal49h.json"
MANIFEST = "8c6e5f7a67b737bd3f3593037cba82ffddb2313b47d711b6393aa378c75c22a5"
ANCESTORS = (*parent.ANCESTORS, parent.FOLDER)
budget = parent.budget


def transition(db):
    boundary = ledger.transition(db)
    if boundary["closedDays"]["210801"] < 342:
        raise ValueError("0.49g 结算日不符")
    boundary["stage"] = parent.FOLDER.name
    boundary.pop("legacyWindows")
    boundary["firstNewRow"] = boundary["importedCalls"] + 1
    if (
        db.execute("SELECT max(rowid) FROM calls").fetchone()[0]
        != boundary["importedCalls"]
    ):
        raise ValueError("原请求序号不连续")
    return boundary


def specification(plan, boundary):
    spec = parent.candidate(plan)
    if (
        policy.fingerprint(spec) != MANIFEST
        or launch29.read(parent.REGISTRATION) != spec
    ):
        raise ValueError("0.49g 记录或配置发生变化")
    if not boundary["includedInLedger"] < budget(spec):
        raise ValueError("累计预算不足")
    spec.update(stage=FOLDER.name, predecessor=MANIFEST)
    spec["continuation49h"] = boundary
    spec["parallel49h"] = concurrency.schedule(spec)
    spec["parallel49h"]["appliesTo"] = "new requests only, per resident, same batch"
    spec["minimumInterval"] = {**spec["minimumInterval"], QWEN: 0.0}
    spec["transport49c"] = dict(
        spec["transport49c"],
        workers=spec["parallel49h"]["workers"],
        qwenInitialSeconds=0,
        qwenMinimumSeconds=0,
    )
    spec["parallel49h"]["onError"] = "respect backoff and retry-after; recover serially"
    spec["parallel49h"]["successSpacing"] = 0
    for path in sorted(Path(__file__).parent.glob("*.py")):
        spec["source"][f"v49h/{path.stem}"] = hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
    return spec


def candidate(plan):
    if not (parent.FOLDER / "PAUSE").is_file():
        raise ValueError("应先暂停 0.49g 并等待全部回执落库")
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
        concurrency.protocol(spec["parallel49h"]),
    ):
        yield
