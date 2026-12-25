"""Seal 0.49e and continue from its last committed day and exact outstanding-day receipts."""

import hashlib
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from unittest.mock import patch

from .. import launch29, launch40, policy, routes16
from ..v48c.recovery import read_only
from ..v49b import study as archive
from ..v49e import study as parent
from . import transport

ROOT = parent.ROOT
FOLDER = ROOT / "runs/formal49f"
OUTPUT = ROOT / "output/occupation49f"
REGISTRATION = ROOT / "plan/formal49f.json"
MANIFEST = "ba28362b3b0f73e637eddf9d1782095ac6afcffd6050a83d3f5d9146e6a43a4f"
ANCESTORS = (*parent.ANCESTORS, parent.FOLDER)
budget = parent.budget


def transition(db):
    boundary = parent.transition(db)
    boundary["stage"] = parent.FOLDER.name
    boundary.pop("legacyWindows")
    first = boundary["closedDays"]["210801"] + 1
    if boundary["unfinishedDayCalls"]:
        first += 1
    boundary["firstDay"] = {"210801": first, "210802": 1}
    return boundary


def specification(plan, boundary):
    spec = parent.candidate(plan)
    if (
        policy.fingerprint(spec) != MANIFEST
        or launch29.read(parent.REGISTRATION) != spec
    ):
        raise ValueError("0.49e 记录或配置发生变化")
    if not boundary["includedInLedger"] < budget(spec):
        raise ValueError("累计预算不足")
    spec.update(stage=FOLDER.name, predecessor=MANIFEST)
    spec["continuation49f"] = boundary
    spec["models"] = [dict(r, max_tokens=None) for r in spec["models"]]
    spec["correspondence"]["formMaxTokens"] = None
    spec["decisionProtocol"]["confirmation"]["structuredResponseLimit"] = None
    spec["output49f"] = {
        "scope": "all models and all phases from continuation49f.firstDay",
        "completion": "omit max_tokens and max_completion_tokens",
        "responseCharacterLimit": None,
        "budgetField": "legacy presentation hash only, never sent as a token limit",
        "reserveOnlyTokens": routes16.SOCIAL_RESERVE,
        "providerLengthFinish": "incomplete, never accepted as a decision",
    }
    for path in sorted(Path(__file__).parent.glob("*.py")):
        spec["source"][f"v49f/{path.stem}"] = hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
    return spec


def candidate(plan):
    if not (parent.FOLDER / "PAUSE").is_file():
        raise ValueError("应先暂停 0.49e 并等待全部回执落库")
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
        transport.protocol(spec),
    ):
        yield
