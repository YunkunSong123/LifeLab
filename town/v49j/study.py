"""Seal 0.49i and continue from its last committed day and exact outstanding-day receipts."""

import hashlib
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from unittest.mock import patch

from .. import launch29, launch40, policy
from ..v48c.recovery import read_only
from ..v49b import study as archive
from ..v49i import study as parent
from . import concurrency, glm, probe

ROOT = parent.ROOT
FOLDER = ROOT / "runs/formal49j"
OUTPUT = ROOT / "output/occupation49j"
REGISTRATION = ROOT / "plan/formal49j.json"
MANIFEST = "0845a8fc8a66d4fa6edfc42dde27f261a9e4c9ccf0ee221c3165c073c82d1c43"
ANCESTORS = (*parent.ANCESTORS, parent.FOLDER)
budget = parent.budget


def transition(db):
    boundary = parent.parent.transition(db)
    if boundary["closedDays"]["210801"] != 360 or boundary["unfinishedDayCalls"]:
        raise ValueError("必须从尚未发出请求的第 361 天切换渠道")
    boundary["stage"] = parent.FOLDER.name
    return boundary


def specification(plan, boundary):
    spec = parent.candidate(plan)
    if (
        policy.fingerprint(spec) != MANIFEST
        or launch29.read(parent.REGISTRATION) != spec
    ):
        raise ValueError("0.49i 记录或配置发生变化")
    spec.update(stage=FOLDER.name, predecessor=MANIFEST, combinedLimit=1500)
    spec["validation49j"] = probe.proof()
    spec["previousSpend"]["probe49j"] = spec["validation49j"]["feeCNY"]
    if not boundary["includedInLedger"] < budget(spec):
        raise ValueError("累计预算不足")
    spec["continuation49j"] = boundary
    spec["models"] = [
        glm.paid(r) if r["model"] == glm.GLM else r for r in spec["models"]
    ]
    spec["glm49j"] = {
        "assignment": glm.GLM,
        "requested": glm.WIRE,
        "provider": "Featherless",
        "firstDay": {"210801": 361, "210802": 1},
        "precision": "FP8",
    }
    concurrency.configure(spec)
    for path in sorted(Path(__file__).parent.glob("*.py")):
        spec["source"][f"v49j/{path.stem}"] = hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
    return spec


def candidate(plan):
    if not (parent.FOLDER / "PAUSE").is_file():
        raise ValueError("应先暂停 0.49i 并等待全部回执落库")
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
        glm.routing(spec["continuation49j"]),
        concurrency.protocol(spec["router49j"]),
    ):
        yield
