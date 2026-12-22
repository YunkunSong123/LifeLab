"""Exploratory layout check using the remaining balance, never an extension of a world."""

import argparse
import hashlib
from pathlib import Path
from unittest.mock import patch

from .. import admit21, launch21, launch29, launch40, policy, routes16
from . import layout, probe

FOLDER = probe.FOLDER.with_name("position45b")
OUTPUT = probe.OUTPUT / "layout"
FIRST_DB = "unavailable-in-offline-distribution"
# All five work samples. For the cost-limited market recheck include both free
# routes and the two cheapest paid routes, preserving all twenty actors per route.
MARKET = {
    "Qwen/Qwen3-8B", "THUDM/GLM-4-9B-0414",
    "ibm-granite/granite-4.2-8b", probe.LLAMA,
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
    spec, tasks = prepare(plan)
    print("复测题数", len(tasks), "上限", spec["cap"], flush=True)
    if not (args.live or args.verify):
        return
    if args.verify and not (FOLDER / "study.sqlite").exists():
        raise ValueError("无复测库")
    plan["models"] = [dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in plan["models"]]
    with (
        launch21.exclusive(FOLDER), layout.protocol(),
        patch.object(probe, "FOLDER", FOLDER), patch.object(probe, "OUTPUT", OUTPUT),
    ):
        probe.archive(spec)
        if args.live:
            probe.dispatch(plan, spec, tasks)
        probe.verify(plan, spec, tasks)


if __name__ == "__main__":
    main()
