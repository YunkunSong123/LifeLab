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
MANIFEST = "unavailable-in-offline-distribution"
DATABASE = "unavailable-in-offline-distribution"


def candidate(plan):
    raise RuntimeError("Historical run unavailable in the offline distribution")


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
