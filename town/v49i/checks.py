"""Replay both sides of the scheduling change with the archived verification machinery."""

from unittest.mock import patch

from ..v49h import checks as previous
from . import study

verify_surveys = previous.verify_surveys


def verify_day(folder, spec, day):
    with patch.object(previous, "study", study):
        return previous.verify_day(folder, spec, day)


def rehearse(plan, spec, old):
    # The archived rehearsal reads its import boundary from continuation49h.
    # Only the temporary ledger uses this alias. The formal manifest keeps both.
    temporary = dict(spec, continuation49h=spec["continuation49i"])
    with patch.object(previous, "study", study):
        return previous.rehearse(plan, temporary, old)
