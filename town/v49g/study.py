"""Seal 0.49f and continue from its last committed day and exact outstanding-day receipts."""

import hashlib
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from unittest.mock import patch

from .. import launch29, launch40, policy
from ..v48c.recovery import read_only
from ..v49b import study as archive
from ..v49f import study as parent
from . import goals

ROOT = parent.ROOT
FOLDER = ROOT / "runs/formal49g"
OUTPUT = ROOT / "output/occupation49g"
REGISTRATION = ROOT / "plan/formal49g.json"
MANIFEST = "80adb2886c9c74eb725c72483bd3279ebce2ffc1bcf0b76d39c0761ba27eba74"
DATABASE = "d5339dc0b327fa3f60c3d1f0df8c7b8cee4ebf3f9b0d6bc39cc15b76364ce1d7"
ANCESTORS = (*parent.ANCESTORS, parent.FOLDER)
budget = parent.budget


def transition(db):
    boundary = parent.transition(db)
    boundary["stage"] = parent.FOLDER.name
    if (
        boundary["closedDays"] != {"210801": 336, "210802": 0}
        or boundary["importedCalls"] != 180117
        or boundary["unfinishedDayCalls"] != 549
    ):
        raise ValueError("不是登记的第337日中断点")
    boundary["firstDay"] = {"210801": 337, "210802": 1}
    # All physical receipts and costs remain in the original order. Replaying
    # the new parser accepts the first reply, so its later retries are unused.
    windows = [f"210801/337/{i}/social/action" for i in (20, 37, 41)]
    keys = [f"{window}/{n}" for window in windows for n in range(2, 9)]
    rows = db.execute(
        "SELECT k,fee FROM calls WHERE k IN (" + ",".join("?" for _ in keys) + ")", keys
    ).fetchall()
    if sorted(k for k, _ in rows) != sorted(keys):
        raise ValueError("旧格式重答回执不完整")
    boundary["superseded"] = keys
    boundary["supersededFeeIncluded"] = round(sum(fee for _, fee in rows), 10)
    return boundary


def specification(plan, boundary):
    spec = parent.candidate(plan)
    if (
        policy.fingerprint(spec) != MANIFEST
        or launch29.read(parent.REGISTRATION) != spec
    ):
        raise ValueError("0.49f 记录或配置发生变化")
    if not boundary["includedInLedger"] < budget(spec):
        raise ValueError("累计预算不足")
    spec.update(stage=FOLDER.name, predecessor=MANIFEST)
    spec["continuation49g"] = boundary
    spec["decisionProtocol"]["goal49g"] = {
        "scope": "all models, social action only, from continuation49g.firstDay",
        "field": "goal",
        "condition": "singleton list, exact keys 编号 and 选项, same current goal option",
        "selection": "first fully valid reply, unchanged downstream validation",
        "superseded": "preserve and charge all retries, never use them to select an action",
    }
    for path in sorted(Path(__file__).parent.glob("*.py")):
        spec["source"][f"v49g/{path.stem}"] = hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
    return spec


def candidate(plan):
    if not (parent.FOLDER / "PAUSE").is_file():
        raise ValueError("应先暂停 0.49f 并等待全部回执落库")
    with read_only(parent.FOLDER) as db:
        boundary = transition(db)
    boundary["database"] = launch40.database_hash(parent.FOLDER)
    if boundary["database"] != DATABASE:
        raise ValueError("0.49f 原账本发生变化")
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
        goals.protocol(spec["continuation49g"]["firstDay"]),
    ):
        yield
