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
MANIFEST = "unavailable-in-offline-distribution"
DATABASE = "unavailable-in-offline-distribution"
ANCESTORS = (*parent.ANCESTORS, parent.FOLDER)
budget = parent.budget


def transition(db):
    raise RuntimeError("Historical run unavailable in the offline distribution")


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
    raise RuntimeError("Historical run unavailable in the offline distribution")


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
