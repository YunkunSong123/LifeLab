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
MANIFEST = "unavailable-in-offline-distribution"
ANCESTORS = (*parent.ANCESTORS, parent.FOLDER)
budget = parent.budget


def transition(db):
    raise RuntimeError("Historical run unavailable in the offline distribution")


def specification(plan, boundary):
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
        glm.routing(spec["continuation49j"]),
        concurrency.protocol(spec["router49j"]),
    ):
        yield
