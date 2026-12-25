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
MANIFEST = "10cb53cbf408c0f96f97f7c184a216bece6d9b721e1635f917fdb099e8632d86"
DATABASE = "8b26c8a71ef5c981a2abbb24eb9b671ddd404c2a332aecf59341debf720051ef"
TRIAL = STOPPED.with_name("probe44_position48b")
FOLDER = study.FOLDER.with_name("formal48b")
REGISTRATION = study.REGISTRATION.with_name("formal48b.json")
OUTPUT = study.OUTPUT.with_name("position48b")
base_candidate = study.candidate
base_allowance = launch44.remaining_trial_budget


def candidate(plan):
    spec = base_candidate(plan)
    failed = launch29.read(STOPPED / "manifest.json")
    if (
        not (STOPPED / "PAUSE").is_file()
        or policy.fingerprint(failed) != MANIFEST
        or launch40.database_hash(STOPPED) != DATABASE
        or failed["previousSpend"] != spec["previousSpend"]
    ):
        raise ValueError("0.48 停机时的来源、费用或账本已变化")
    launch40.verify_archive(STOPPED / "town-source.zip", failed)
    count, spent = launch40.ledger(STOPPED, failed, {1: 0})
    if (count, spent) != (204, 0.117416088):
        raise ValueError("0.48 已付回执或费用不符")
    spec["previousSpend"][STOPPED.name] = spent
    spec["stage"] = FOLDER.name
    spec["stopped48"] = {"manifest": MANIFEST, "database": DATABASE}
    spec["decisionProtocol"]["workRetry48b"] = {
        "first": "unchanged",
        "allowedValuesInShownOrder": 2,
        "explicitFieldLabels": 3,
        "repeatActionsWithCodes": 4,
    }
    for path in sorted(Path(__file__).parent.glob("*.py")):
        spec["source"][f"v48b/{path.stem}"] = hashlib.sha256(path.read_bytes()).hexdigest()
    launch40.budget(spec)
    return spec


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
