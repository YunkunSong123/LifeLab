"""Version-isolated replay, trial and new-world entry point for the 0.48b retry correction."""

import hashlib
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from .. import launch29, launch40, launch44, policy
from ..v48 import __main__ as runner
from ..v48 import study
from . import retry

STOPPED = study.TRIAL
MANIFEST = "unavailable-in-offline-distribution"
DATABASE = "unavailable-in-offline-distribution"
TRIAL = STOPPED.with_name("probe44_position48b")
FOLDER = study.FOLDER.with_name("formal48b")
REGISTRATION = study.REGISTRATION.with_name("formal48b.json")
OUTPUT = study.OUTPUT.with_name("position48b")
base_candidate = study.candidate
base_allowance = launch44.remaining_trial_budget


def candidate(plan):
    raise RuntimeError("Historical run unavailable in the offline distribution")


def allowance(spec):
    return round(base_allowance(spec) - spec["previousSpend"].get(STOPPED.name, 0), 10)


@contextmanager
def version():
    with (
        retry.protocol(),
        patch.object(launch44, "remaining_trial_budget", allowance),
        patch.multiple(
            study,
            candidate=candidate,
            FOLDER=FOLDER,
            TRIAL=TRIAL,
            REGISTRATION=REGISTRATION,
            OUTPUT=OUTPUT,
        ),
    ):
        yield


if __name__ == "__main__":
    with version():
        runner.main()
