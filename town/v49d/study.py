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
MANIFEST = "unavailable-in-offline-distribution"
ANCESTORS = (archive.parent.FOLDER, archive.FOLDER, parent.FOLDER)


def candidate(plan):
    raise RuntimeError("Historical run unavailable in the offline distribution")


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
