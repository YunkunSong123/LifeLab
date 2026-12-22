"""A separate direct-only test of menu wording, order and response consistency."""

import argparse
import hashlib
from pathlib import Path
from unittest.mock import patch

from .. import admit21, launch21, launch29, launch40, policy, routes16
from ..v45 import probe
from ..v46 import low, study as paired
from . import cases, menu

FOLDER = launch21.ROOT / "runs" / "menu47"
OUTPUT = launch21.ROOT / "output" / "menu47"
CAP = 2.5
PREVIOUS = {
    paired.FOLDER: "unavailable-in-offline-distribution",
    low.FOLDER: "unavailable-in-offline-distribution",
}


def prepare(plan):
    raise RuntimeError("Historical run unavailable in the offline distribution")


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    runtime = dict(plan, models=[dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in plan["models"]])
    spec, jobs = prepare(plan)
    print("直接回答题数", len(jobs), "预算", spec["cap"], spec["questions"], flush=True)
    if not (args.live or args.verify):
        return
    if args.verify and not (FOLDER / "study.sqlite").exists():
        raise ValueError("缺少回执")
    with (
        launch21.exclusive(FOLDER), patch.object(paired, "FOLDER", FOLDER),
        patch.object(paired, "OUTPUT", OUTPUT), patch.object(probe, "FOLDER", FOLDER),
    ):
        paired.archive(spec)
        if args.live:
            probe.dispatch(runtime, spec, [q for _, _, q, _ in jobs])
        paired.verify(runtime, spec, jobs)


if __name__ == "__main__":
    main()
