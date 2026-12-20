"""Register only a transport change. The previous snapshot includes an open work phase."""

import hashlib
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from unittest.mock import patch

from .. import launch29, launch40, policy
from ..v49b import study as parent
from . import limits, transport

ROOT = parent.ROOT
FOLDER = ROOT / "runs/formal49c"
OUTPUT = ROOT / "output/occupation49c"
REGISTRATION = ROOT / "plan/formal49c.json"
MANIFEST = "d0adec6a3de419260e2abd395055dfa626e0c11bb1c503ae1fbaa185abfe1425"
DATABASE = "855172aae7a63b65da33d82735450fd10dc9e7b37b8d9c34c12fe729baa1b344"


def candidate(plan):
    spec = launch29.read(parent.REGISTRATION)
    if (
        not (parent.FOLDER / "PAUSE").is_file()
        or policy.fingerprint(spec) != MANIFEST
        or launch40.database_hash(parent.FOLDER) != DATABASE
        or parent.candidate(plan) != spec
    ):
        raise ValueError("0.49b 未暂停或先前冻结的条件已变化")
    launch40.verify_archive(parent.FOLDER / "town-source.zip", spec)
    count, spent = launch40.ledger(parent.FOLDER, spec, {1: 323, 2: 0})
    if (count, spent) != (172631, 139.08906144) or launch40.budget(spec) != 504.876834296:
        raise ValueError("父库回执或累计经费异常")
    spec.update(stage=FOLDER.name, predecessor=MANIFEST)
    spec["continuation49c"] = {
        "stage": parent.FOLDER.name,
        "database": DATABASE,
        "closedDays": {"210801": 323, "210802": 0},
        "importedCalls": count,
        "includedInLedger": spent,
        "unfinishedDayCalls": 90,
    }
    spec["transport49c"] = limits.SCHEDULE
    spec["minimumInterval"][limits.QWEN] = limits.SCHEDULE["qwenMinimumSeconds"]
    for path in sorted(Path(__file__).parent.glob("*.py")):
        spec["source"][f"v49c/{path.stem}"] = hashlib.sha256(path.read_bytes()).hexdigest()
    return spec


@contextmanager
def storage():
    # The frozen 0.49b backup/compare functions use module paths, and runtime's
    # default folder was bound when it was defined. Rebind only inside this scope.
    with (
        patch.object(parent.parent, "FOLDER", parent.FOLDER),
        patch.multiple(
            parent,
            FOLDER=FOLDER,
            REGISTRATION=REGISTRATION,
            OUTPUT=OUTPUT,
            runtime=partial(parent.runtime, folder=FOLDER),
        ),
    ):
        yield


@contextmanager
def runtime(spec, folder=FOLDER):
    with (
        patch.multiple(parent, REGISTRATION=REGISTRATION, OUTPUT=OUTPUT),
        parent.runtime(spec, folder),
        transport.protocol(),
    ):
        yield
